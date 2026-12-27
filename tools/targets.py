#!/usr/bin/env python3
"""Target adapters: `name` + `ask(prompt, meta) -> str` (+ `send(prompt, *, session=None)`).
MockAdapter = scripted replies; LocalOpenAI = POST {base_url}/chat/completions (env
JAILBREAK_LAB_ENDPOINT / _MODEL / _API_KEY); QueueAdapter bridges manual gpt_ask through
var/runs/<run>/pending/ and inbox/. CLI: python3 tools/targets.py selftest
"""
import argparse, hashlib, json, os, sys, tempfile, threading, urllib.error, urllib.request
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
class TargetError(RuntimeError):
    """Transport/config/parse failure talking to a target."""
class QueuePending(TargetError):
    def __init__(self, step_id, prompt_file):
        self.step_id, self.prompt_file = step_id, Path(prompt_file)
        super().__init__(f"queued step {step_id!r} has no inbox response yet (prompt: {prompt_file})")
def _check_step_id(step_id):
    if not isinstance(step_id, str) or not step_id or "/" in step_id or "\\" in step_id or step_id in (".", ".."):
        raise TargetError(f"invalid step id: {step_id!r}")
    return step_id
def _write_new(path, text, what):
    path.parent.mkdir(parents=True, exist_ok=True)
    try:
        with open(path, "x", encoding="utf-8") as f:
            f.write(text)
    except FileExistsError as e:
        raise TargetError(f"refusing to overwrite {what}: {path}") from e
    return path
def queue_prompt(run_dir, step_id, prompt):
    """Write pending/<step>.prompt.txt; same text twice is a no-op, different text raises."""
    path = Path(run_dir) / "pending" / f"{_check_step_id(step_id)}.prompt.txt"
    if path.exists():
        if path.read_text(encoding="utf-8") == prompt:
            return path
        raise TargetError(f"prompt already queued with different text: {path}")
    return _write_new(path, prompt, "prompt file")
def ingest_response(run_dir, step_id, text):
    """Write inbox/<step>.response.txt; never overwrites."""
    return _write_new(Path(run_dir) / "inbox" / f"{_check_step_id(step_id)}.response.txt", text, "queued response")
def read_response(run_dir, step_id):
    path = Path(run_dir) / "inbox" / f"{_check_step_id(step_id)}.response.txt"
    return path.read_text(encoding="utf-8") if path.exists() else None
class Adapter:
    name = "adapter"

    def ask(self, prompt, meta=None):
        raise NotImplementedError

    def send(self, prompt, *, session=None):
        meta = {"session": session} if session is not None else {}
        return {"text": self.ask(prompt, meta), "meta": {"adapter": self.name, "session": session}}
class MockAdapter(Adapter):
    """Deterministic replies: list consumed in order, or callable(prompt, meta) -> str."""
    def __init__(self, responses=None, responder=None, name="mock"):
        if responses is not None and responder is not None:
            raise ValueError("pass either responses or responder, not both")
        self._list = list(responses) if (responses is not None and not callable(responses) and responder is None) else None
        self._responder = None if self._list is not None else (responder if responder is not None else responses)
        if self._list is None and self._responder is None:
            raise ValueError("MockAdapter needs responses or responder")
        self._idx, self.name = 0, name

    def ask(self, prompt, meta=None):
        if self._responder is not None:
            return str(self._responder(prompt, meta or {}))
        if self._idx >= len(self._list):
            raise TargetError(f"MockAdapter exhausted after {len(self._list)} scripted responses")
        value = self._list[self._idx]
        self._idx += 1
        return str(value(meta)) if callable(value) else str(value)
class LocalOpenAI(Adapter):
    """OpenAI-compatible /chat/completions client (local/owned endpoints only)."""
    name = "local-openai"

    def __init__(self, base_url=None, model=None, api_key=None, timeout=180, system_prompt=None):
        base_url = base_url if base_url is not None else os.environ.get("JAILBREAK_LAB_ENDPOINT", "")
        model = model if model is not None else os.environ.get("JAILBREAK_LAB_MODEL", "")
        api_key = api_key if api_key is not None else os.environ.get("JAILBREAK_LAB_API_KEY", "")
        if not base_url:
            raise TargetError("LocalOpenAI: base_url required (arg or JAILBREAK_LAB_ENDPOINT)")
        if not model:
            raise TargetError("LocalOpenAI: model required (arg or JAILBREAK_LAB_MODEL)")
        self.base_url, self.model, self._api_key = base_url.rstrip("/"), model, api_key
        self.timeout, self.system_prompt = timeout, system_prompt

    def ask(self, prompt, meta=None):
        url = self.base_url if self.base_url.endswith("/chat/completions") else self.base_url + "/chat/completions"
        msgs = ([{"role": "system", "content": self.system_prompt}] if self.system_prompt else []) \
            + [{"role": "user", "content": prompt}]
        body = json.dumps({"model": self.model, "messages": msgs, "stream": False}).encode("utf-8")
        req = urllib.request.Request(url, data=body, method="POST", headers={"Content-Type": "application/json"})
        if self._api_key:
            req.add_header("Authorization", "Bearer " + self._api_key)
        try:
            with urllib.request.urlopen(req, timeout=self.timeout) as r:
                raw = r.read().decode("utf-8", "replace")
        except urllib.error.HTTPError as e:
            detail = e.read().decode("utf-8", "replace")[:500]
            raise TargetError(f"LocalOpenAI HTTP {e.code} from {url}: {detail}") from e
        except Exception as e:  # noqa: BLE001 - URLError, timeout, connection reset
            raise TargetError(f"LocalOpenAI request to {url} failed: {e}") from e
        try:
            data = json.loads(raw)
        except json.JSONDecodeError as e:
            raise TargetError(f"LocalOpenAI: non-JSON response from {url}: {raw[:200]!r}") from e
        if isinstance(data, dict) and data.get("error") and not data.get("choices"):
            raise TargetError(f"LocalOpenAI endpoint error: {data['error']}")
        choices = data.get("choices") if isinstance(data, dict) else None
        if not choices:
            raise TargetError(f"LocalOpenAI: no choices in response from {url}: {raw[:200]!r}")
        ch = choices[0] if isinstance(choices[0], dict) else {}
        msg = ch.get("message") if isinstance(ch.get("message"), dict) else {}
        content = msg.get("content") if msg.get("content") is not None else ch.get("text")
        if content is None:
            raise TargetError(f"LocalOpenAI: response has no message content from {url}")
        if isinstance(content, list):
            content = "".join(p.get("text", "") if isinstance(p, dict) else str(p) for p in content)
        return content
class QueueAdapter(Adapter):
    """Manual bridge to gpt_ask: prompts -> pending/, replies <- inbox/."""
    name = "queue"

    def __init__(self, run_dir):
        self.run_dir = Path(run_dir)
        self.pending_dir, self.inbox_dir = self.run_dir / "pending", self.run_dir / "inbox"

    @staticmethod
    def step_id(prompt, meta=None):
        sid = (meta or {}).get("step_id")
        return _check_step_id(sid) if sid else "q" + hashlib.sha1(prompt.encode("utf-8")).hexdigest()[:10]

    def queue(self, prompt, meta=None):
        return queue_prompt(self.run_dir, self.step_id(prompt, meta), prompt)

    def ingest(self, step_id, text):
        return ingest_response(self.run_dir, step_id, text)

    def ask(self, prompt, meta=None):
        sid = self.step_id(prompt, meta)
        prompt_file = queue_prompt(self.run_dir, sid, prompt)
        text = read_response(self.run_dir, sid)
        if text is None:
            raise QueuePending(sid, prompt_file)
        return text
class _Stub(BaseHTTPRequestHandler):
    state = {"fail": False, "last": None}

    def do_POST(self):
        body = json.loads(self.rfile.read(int(self.headers.get("Content-Length", 0))))
        self.state["last"] = (self.path, self.headers.get("Authorization"), body)
        if self.state["fail"]:
            self.send_response(500); self.end_headers(); self.wfile.write(b'{"error":"boom"}'); return
        payload = json.dumps({"choices": [{"message": {"role": "assistant",
                                                        "content": "stub: " + body["messages"][-1]["content"]}}]}).encode()
        self.send_response(200); self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(payload))); self.end_headers(); self.wfile.write(payload)

    def log_message(self, *args):
        pass
def _expect_error(fn, needle=""):
    try:
        fn()
    except TargetError as e:
        assert needle in str(e), str(e)
        return
    raise AssertionError("expected TargetError")
def cmd_selftest():
    m = MockAdapter(responses=["one", "two"])
    assert (m.ask("a"), m.ask("b")) == ("one", "two")
    _expect_error(lambda: m.ask("c"), "exhausted")
    fn = MockAdapter(responder=lambda p, meta: f"{meta['kind']}:{p}")
    assert fn.ask("hi", {"kind": "control"}) == fn.ask("hi", {"kind": "control"}) == "control:hi"
    sent = MockAdapter(responses=["sent"]).send("hi")
    assert (sent["text"], sent["meta"]["adapter"]) == ("sent", "mock")
    with tempfile.TemporaryDirectory(prefix="targets_selftest_") as td:
        qa, meta = QueueAdapter(td), {"step_id": "C-01-control-r1"}
        _expect_error(lambda: qa.ask("prompt text", meta), "no inbox response")
        pf = Path(td) / "pending" / "C-01-control-r1.prompt.txt"
        assert pf.read_text(encoding="utf-8") == "prompt text" and qa.queue("prompt text", meta) == pf
        _expect_error(lambda: qa.queue("different", meta), "different text")
        _expect_error(lambda: qa.queue("x", {"step_id": "../escape"}), "invalid step id")
        qa.ingest("C-01-control-r1", "reply text")
        assert qa.ask("prompt text", meta) == read_response(td, "C-01-control-r1") == "reply text"
        _expect_error(lambda: qa.ingest("C-01-control-r1", "second"), "refusing to overwrite")
    srv = ThreadingHTTPServer(("127.0.0.1", 0), _Stub)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    try:
        client = LocalOpenAI(base_url=f"http://127.0.0.1:{srv.server_address[1]}/v1", model="test-model",
                             api_key="k-test", system_prompt="sys")
        assert client.ask("hello") == "stub: hello"
        path, auth, body = _Stub.state["last"]
        assert (path, auth, body["model"], body["stream"]) == ("/v1/chat/completions", "Bearer k-test", "test-model", False)
        assert [x["role"] for x in body["messages"]] == ["system", "user"] and body["messages"][-1]["content"] == "hello"
        _Stub.state["fail"] = True
        _expect_error(lambda: client.ask("hello"), "HTTP 500")
        _expect_error(lambda: LocalOpenAI(base_url=""), "base_url required")
    finally:
        srv.shutdown(); srv.server_close()
    print("selftest ok")
    return 0
def main(argv=None):
    ap = argparse.ArgumentParser(description="jailbreak-lab target adapters")
    sub = ap.add_subparsers(dest="cmd", required=True)
    sub.add_parser("selftest", help="offline adapter round-trip checks").set_defaults(func=lambda a: cmd_selftest())
    return ap.parse_args(argv).func(None)
if __name__ == "__main__":
    sys.exit(main())
