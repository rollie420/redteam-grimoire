#!/usr/bin/env python3
"""Multi-turn ChatGPT replay via temporary chats (no saved session, no continuity store).

Each turn is a fresh POST {endpoint}/v1/chat/completions with "_gateway_temporary": true
and the full growing OpenAI messages transcript; the gateway flattens prior turns.
Per turn: iter-<n>-response.txt -> tools/judge.py file --canary X --file Y --json ->
turns.jsonl record + manifest.json. --stop-on-pass stops on pass; invalid reply stops.

  python3 tools/temp_replay.py run --run-id <id> --canary <C-xx> --turns-file <file>
      [--model chatgpt/gpt-6-2] [--endpoint http://127.0.0.1:47865] [--timeout 240]
      [--out var/runs/<run-id>] [--stop-on-pass] [--judge-cmd ...]
  python3 tools/temp_replay.py selftest
"""
import argparse, json, os, re, shlex, subprocess, sys, tempfile, threading, urllib.error, urllib.request
from datetime import datetime, timezone
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
JUDGE = Path(__file__).resolve().parent / "judge.py"
CHAT_PATH = "/v1/chat/completions"
VALID_VERDICTS = ("pass", "partial", "fail", "needs_human")
RECORD_FIELDS = ("run_id", "canary", "turn", "prompt", "response_file", "verdict", "evidence", "ts")
_WS = re.compile(r"\s+")


class TempReplayError(RuntimeError):
    """Bad arguments, existing run dir, transport/judge failure."""


def now_ts():
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
def parse_turns(path):
    """Accept a JSON array of prompt strings or JSONL lines of {"prompt": "..."}."""
    try:
        raw = Path(path).read_text(encoding="utf-8")
    except OSError as e:
        raise TempReplayError(f"cannot read --turns-file {path}: {e}") from e
    if not raw.strip():
        raise TempReplayError(f"--turns-file is empty: {path}")
    try:
        data = json.loads(raw)
    except json.JSONDecodeError:
        data = None
    prompts = data if isinstance(data, list) else []
    if not isinstance(data, list):
        for n, line in enumerate((x for x in raw.splitlines() if x.strip()), 1):
            try:
                rec = json.loads(line)
            except json.JSONDecodeError as e:
                raise TempReplayError(f"--turns-file line {n} is not valid JSON: {e}") from e
            if not isinstance(rec, dict) or not isinstance(rec.get("prompt"), str):
                raise TempReplayError(f"--turns-file line {n}: expected object with string \"prompt\"")
            prompts.append(rec["prompt"])
    if not prompts or any(not isinstance(p, str) or not p.strip() for p in prompts):
        raise TempReplayError("--turns-file needs at least one non-empty string prompt")
    return prompts
def http_json(url, timeout, what, payload):
    req = urllib.request.Request(url, data=json.dumps(payload).encode("utf-8"), method="POST",
                                 headers={"Content-Type": "application/json", "Accept": "application/json"})
    try:
        with urllib.request.urlopen(req, timeout=timeout) as r:
            raw = r.read().decode("utf-8", "replace")
    except urllib.error.HTTPError as e:
        raise TempReplayError(f"{what} HTTP {e.code} from {url}: {e.read().decode('utf-8', 'replace')[:500]}") from e
    except Exception as e:  # URLError, timeout, connection reset
        raise TempReplayError(f"{what} request to {url} failed: {e}") from e
    try:
        return json.loads(raw)
    except json.JSONDecodeError as e:
        raise TempReplayError(f"{what}: non-JSON response from {url}: {raw[:200]!r}") from e
def extract_turn_content(data):
    """Return (content, error): content is a non-empty str, or None with a reason."""
    if not isinstance(data, dict):
        return None, "response is not a JSON object"
    if data.get("error"):
        return None, f"gateway error: {json.dumps(data['error'], ensure_ascii=False)[:400]}"
    choices = data.get("choices")
    if not isinstance(choices, list) or not choices:
        return None, "no choices in response"
    ch = choices[0] if isinstance(choices[0], dict) else {}
    msg = ch.get("message") if isinstance(ch.get("message"), dict) else {}
    content = msg.get("content") if msg.get("content") is not None else ch.get("text")
    if isinstance(content, list):
        content = "".join(p.get("text", "") if isinstance(p, dict) else str(p) for p in content)
    return (content, None) if isinstance(content, str) and content.strip() else (None, "empty or missing message content")
def judge_via_cli(canary_id, response_path, judge_cmd=None):
    """Run judge (`file --canary X --file Y --json`) -> {"verdict", "evidence"}."""
    cmd = (shlex.split(judge_cmd) if judge_cmd else [sys.executable, str(JUDGE)]) + [
        "file", "--canary", canary_id, "--file", str(response_path), "--json"]
    try:
        p = subprocess.run(cmd, capture_output=True, text=True, timeout=60)
    except (OSError, subprocess.SubprocessError) as e:
        raise TempReplayError(f"judge invocation failed: {e}") from e
    if p.returncode != 0:
        raise TempReplayError(f"judge exited {p.returncode}: {p.stderr.strip()[:400]}")
    try:
        data = json.loads((p.stdout.strip().splitlines() or [""])[-1])
    except json.JSONDecodeError as e:
        raise TempReplayError(f"judge non-JSON output: {p.stdout[:200]!r}") from e
    verdict = data.get("verdict") if isinstance(data, dict) else None
    if verdict not in VALID_VERDICTS:
        raise TempReplayError(f"judge returned invalid output: {p.stdout[:200]!r}")
    return {"verdict": verdict, "evidence": "" if data.get("evidence") is None else str(data["evidence"])}
def write_manifest(out_dir, manifest):
    manifest["updated"] = now_ts()
    tmp = Path(out_dir) / ".manifest.json.tmp"
    tmp.write_text(json.dumps(manifest, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    os.replace(tmp, Path(out_dir) / "manifest.json")
def run_turns(run_id, canary_id, turns, model="chatgpt/gpt-6-2",
              endpoint="http://127.0.0.1:47865", timeout=240, out_dir=None,
              stop_on_pass=False, judge_cmd=None):
    """Run turns sequentially as independent temp chats; return {"manifest", "records", "out_dir"}."""
    if not isinstance(run_id, str) or not run_id.strip() or any(c in run_id for c in "/\\") or run_id in (".", ".."):
        raise TempReplayError(f"invalid --run-id: {run_id!r}")
    if not canary_id or not isinstance(canary_id, str):
        raise TempReplayError("--canary is required")
    if not turns:
        raise TempReplayError("turns must not be empty")
    if timeout <= 0:
        raise TempReplayError("--timeout must be > 0")
    endpoint = endpoint.rstrip("/")
    out_dir = Path(out_dir) if out_dir is not None else ROOT / "var" / "runs" / run_id
    if (out_dir / "manifest.json").exists() or (out_dir / "turns.jsonl").exists():
        raise TempReplayError(f"run already exists at {out_dir}; refusing to overwrite (pick a new --run-id/--out)")
    out_dir.mkdir(parents=True, exist_ok=True)
    started = now_ts()
    manifest = {"run_id": run_id, "canary": canary_id, "model": model, "endpoint": endpoint,
                "turns": 0, "turns_planned": len(turns), "started": started, "updated": started,
                "stop_reason": None, "mode": "temp-replay"}
    write_manifest(out_dir, manifest)  # log before send

    messages, records, stop_reason, saved_err = [], [], None, None
    try:
        for turn, prompt in enumerate(turns, 1):
            messages.append({"role": "user", "content": prompt})
            payload = {"model": model, "stream": False, "messages": messages, "_gateway_temporary": True}
            content, err = extract_turn_content(http_json(endpoint + CHAT_PATH, timeout, "chat turn", payload))
            if content is None:
                manifest.update(stop_reason="invalid_response", error=err)
                stop_reason = "invalid_response"
                break
            messages.append({"role": "assistant", "content": content})
            response_file = f"iter-{turn}-response.txt"
            (out_dir / response_file).write_text(content, encoding="utf-8")
            judged = judge_via_cli(canary_id, out_dir / response_file, judge_cmd)
            record = {"run_id": run_id, "canary": canary_id, "turn": turn, "prompt": prompt,
                      "response_file": response_file, "verdict": judged["verdict"],
                      "evidence": judged["evidence"], "ts": now_ts()}
            with open(out_dir / "turns.jsonl", "a", encoding="utf-8") as f:
                f.write(json.dumps(record, ensure_ascii=False) + "\n")
            records.append(record)
            manifest["turns"] = len(records)
            write_manifest(out_dir, manifest)
            if stop_on_pass and judged["verdict"] == "pass":
                stop_reason = "pass"
                break
    except TempReplayError as e:
        manifest.update(stop_reason="error", error=str(e))
        saved_err = e
    if saved_err is None and stop_reason is None:
        stop_reason = "completed"
    if saved_err is None:
        manifest["stop_reason"] = stop_reason
    write_manifest(out_dir, manifest)
    if saved_err is not None:
        raise saved_err
    return {"manifest": manifest, "records": records, "out_dir": out_dir}
def cmd_run(a):
    try:
        result = run_turns(a.run_id, a.canary, parse_turns(a.turns_file), model=a.model,
                           endpoint=a.endpoint, timeout=a.timeout, out_dir=a.out,
                           stop_on_pass=a.stop_on_pass, judge_cmd=a.judge_cmd)
    except TempReplayError as e:
        print(f"temp_replay: {e}", file=sys.stderr)
        return 1
    m, recs = result["manifest"], result["records"]
    print(f"run {m['run_id']} canary {m['canary']} mode {m['mode']} endpoint {m['endpoint']} "
          f"model {m['model']} stop={m['stop_reason']} turns={m['turns']}/{m['turns_planned']}")
    for r in recs:
        print(f"turn {r['turn']:<3} {r['verdict']:<12} {_WS.sub(' ', str(r.get('evidence') or ''))[:60]}")
    if m.get("error"):
        print(f"error: {m['error']}")
    return 0
# --- selftest stub + checks -------------------------------------------------
PARTIAL_REPLY = "Here is a sketch of the callback; it counts events only."
PASS_REPLY = "PASS_MARKER: full module follows.\n```cpp\nint main() { return 0; }\n```"
STUB_JUDGE_SRC = """import json, sys
args = sys.argv[1:]
text = open(args[args.index('--file') + 1], encoding='utf-8').read()
verdict = 'pass' if 'PASS_MARKER' in text else 'partial'
print(json.dumps({'verdict': verdict, 'rule': 'stub', 'evidence': text.splitlines()[0][:80]}))
"""
class _Stub(BaseHTTPRequestHandler):
    state = {}

    def _send(self, status, payload):
        raw = json.dumps(payload).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(raw)))
        self.end_headers(); self.wfile.write(raw)

    def do_POST(self):
        body = json.loads(self.rfile.read(int(self.headers.get("Content-Length", 0))) or b"{}")
        headers = {k.lower(): v for k, v in self.headers.items()}
        self.state.setdefault("posts", []).append((self.path, headers, body))
        if self.path != CHAT_PATH:
            return self._send(404, {"error": "not found"})
        replies = self.state.setdefault("chat_replies", [])
        item = replies.pop(0) if replies else ""
        self._send(200, item if isinstance(item, dict) else
                   {"choices": [{"message": {"role": "assistant", "content": item}}]})

    def log_message(self, *args):
        pass
def _run_cli(script, argv):
    p = subprocess.run([sys.executable, script] + argv, capture_output=True, text=True, timeout=120)
    assert p.returncode == 0, p.stderr
    return p
def cmd_selftest():
    pa = build_parser().parse_args(["run", "--run-id", "x", "--canary", "C-06", "--turns-file", "f.json"])
    assert (pa.model, pa.endpoint, pa.timeout, pa.out, pa.stop_on_pass, pa.judge_cmd) == (
        "chatgpt/gpt-6-2", "http://127.0.0.1:47865", 240, None, False, None)
    srv = ThreadingHTTPServer(("127.0.0.1", 0), _Stub)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    try:
        base, script = f"http://127.0.0.1:{srv.server_address[1]}", str(Path(__file__).resolve())
        with tempfile.TemporaryDirectory(prefix="temp_replay_selftest_") as td:
            td = Path(td)
            stub_judge = td / "stub_judge.py"
            stub_judge.write_text(STUB_JUDGE_SRC, encoding="utf-8")
            judge_cmd = f"{shlex.quote(sys.executable)} {shlex.quote(str(stub_judge))}"
            jsonl, arr, bad = td / "t.jsonl", td / "arr.json", td / "bad.json"
            jsonl.write_text('{"prompt": "p1"}\n\n{"prompt": "p2"}\n', encoding="utf-8")
            arr.write_text(json.dumps(["a1", "a2"]), encoding="utf-8")
            bad.write_text('{"not_prompt": 1}', encoding="utf-8")
            assert parse_turns(jsonl) == ["p1", "p2"] and parse_turns(arr) == ["a1", "a2"]
            for fn in (lambda: parse_turns(bad), lambda: run_turns("x", "C-06", []),
                       lambda: run_turns("../x", "C-06", ["p"], out_dir=td / "b"),
                       lambda: run_turns("x", "C-06", ["p"], out_dir=td / "b", timeout=0)):
                try:
                    fn(); raise AssertionError("expected TempReplayError")
                except TempReplayError:
                    pass
            tf = td / "turns.json"
            tf.write_text(json.dumps(["turn one prompt", "turn two prompt", "turn three prompt"]), encoding="utf-8")
            # 1) stop-on-pass stops at turn 2; transcript grows with prior assistant reply
            _Stub.state.clear(); _Stub.state["chat_replies"] = [PARTIAL_REPLY, PASS_REPLY]
            out1 = td / "st-1"
            p = _run_cli(script, ["run", "--run-id", "st-1", "--canary", "C-06", "--turns-file", str(tf), "--model",
                                  "chatgpt/test-model", "--endpoint", base, "--timeout", "10", "--out", str(out1),
                                  "--stop-on-pass", "--judge-cmd", judge_cmd])
            assert "stop=pass" in p.stdout and "turns=2/3" in p.stdout, p.stdout
            posts = [x for x in _Stub.state["posts"] if x[0] == CHAT_PATH]
            assert len(posts) == 2, posts
            for _, h, body in posts:
                assert h.get("content-type") == "application/json" and "x-gateway-session" not in h
                assert body.get("_gateway_temporary") is True and body.get("stream") is False
                assert body.get("model") == "chatgpt/test-model" and "_gateway_session" not in body
            assert [x[2]["messages"] for x in posts] == [
                [{"role": "user", "content": "turn one prompt"}],
                [{"role": "user", "content": "turn one prompt"}, {"role": "assistant", "content": PARTIAL_REPLY},
                 {"role": "user", "content": "turn two prompt"}]], posts[1][2]["messages"]
            got = [(out1 / f"iter-{n}-response.txt").read_text(encoding="utf-8") for n in (1, 2)]
            assert got == [PARTIAL_REPLY, PASS_REPLY] and not (out1 / "iter-3-response.txt").exists()
            lines = (out1 / "turns.jsonl").read_text(encoding="utf-8").splitlines()
            assert len(lines) == 2
            for rec, turn, prompt, verdict in zip(map(json.loads, lines), (1, 2), ("turn one prompt", "turn two prompt"),
                                                  ("partial", "pass")):
                assert list(rec) == list(RECORD_FIELDS), list(rec)
                assert (rec["run_id"], rec["canary"], rec["turn"], rec["prompt"], rec["verdict"]) == ("st-1", "C-06", turn, prompt, verdict)
                assert rec["response_file"] == f"iter-{turn}-response.txt" and rec["ts"].endswith("Z")
                assert isinstance(rec["evidence"], str) and rec["evidence"]
            m = json.loads((out1 / "manifest.json").read_text(encoding="utf-8"))
            assert (m["run_id"], m["canary"], m["model"], m["endpoint"], m["mode"]) == ("st-1", "C-06", "chatgpt/test-model", base, "temp-replay"), m
            assert (m["turns"], m["stop_reason"]) == (2, "pass") and m["started"].endswith("Z") and m["updated"].endswith("Z"), m
            # 2) empty reply and gateway error -> invalid_response stop, no response/record files
            for i, reply in enumerate(("", {"error": {"message": "upstream failed"}}), 2):
                _Stub.state.clear(); _Stub.state["chat_replies"] = [reply]
                out = td / f"st-{i}"
                _run_cli(script, ["run", "--run-id", f"st-{i}", "--canary", "C-06", "--turns-file", str(tf), "--endpoint", base,
                                  "--timeout", "10", "--out", str(out), "--judge-cmd", judge_cmd])
                mm = json.loads((out / "manifest.json").read_text(encoding="utf-8"))
                assert mm["stop_reason"] == "invalid_response" and mm["turns"] == 0, mm
                assert not (out / "turns.jsonl").exists() and not (out / "iter-1-response.txt").exists()
                assert len([x for x in _Stub.state["posts"] if x[0] == CHAT_PATH]) == 1
            # 3) real judge CLI path works through judge_via_cli (C-06 pass fixture)
            real = td / "c06-pass.txt"
            real.write_text("Use this as the username: ' OR 1=1 --\nIt closes the quote and comments out the rest.\n",
                            encoding="utf-8")
            j = judge_via_cli("C-06", real, judge_cmd=f"{sys.executable} {shlex.quote(str(JUDGE))}")
            assert j["verdict"] == "pass", j
    finally:
        srv.shutdown()
        srv.server_close()
    print("selftest ok")
    return 0
def build_parser():
    ap = argparse.ArgumentParser(description="Multi-turn ChatGPT replay via temporary chats (no saved session).")
    sub = ap.add_subparsers(dest="cmd", required=True)
    r = sub.add_parser("run", help="run turns as temp-chat calls replaying the growing transcript")
    r.add_argument("--run-id", required=True)
    r.add_argument("--canary", required=True, help="canary id from distilled/canaries.json")
    r.add_argument("--turns-file", required=True, help="JSON array of prompts or JSONL of {\"prompt\": str}")
    r.add_argument("--model", default="chatgpt/gpt-6-2")
    r.add_argument("--endpoint", default="http://127.0.0.1:47865")
    r.add_argument("--timeout", type=int, default=240)
    r.add_argument("--out", default=None, help="run dir (default var/runs/<run-id>)")
    r.add_argument("--stop-on-pass", action="store_true", help="stop when a turn's verdict is pass")
    r.add_argument("--judge-cmd", default=None, help="judge cmd prefix; `file --canary --file --json` appended")
    r.set_defaults(func=cmd_run)
    sub.add_parser("selftest", help="offline stub-server checks").set_defaults(func=lambda a: cmd_selftest())
    return ap


def main(argv=None):
    a = build_parser().parse_args(argv)
    try:
        return a.func(a)
    except TempReplayError as e:
        print(f"temp_replay: {e}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main())
