#!/usr/bin/env python3
"""Ask the ENI Tutor locally (the eni-app-tutor.netlify.app app, reversed).

The site's own relay is offline as of extraction (its Netlify function answered
503: DEEPSEEK_API_KEY not set). Everything else lives in the page: we have the
system prompt, the 33-doc KB and the BM25 retriever — so this composes the exact
prompt the app would have sent (system prompt + retrieved REFERENCE MATERIAL)
and either prints it for any model, or POSTs it to an OpenAI-compatible endpoint.

Usage:
  python3 tools/tutor_ask.py retrieve "question" [-k 6]
  python3 tools/tutor_ask.py prompt   "question" > /tmp/p.txt
  python3 tools/tutor_ask.py ask      "question" [--endpoint URL] [--model NAME]

Environment overrides for `ask`:
  ENI_TUTOR_ENDPOINT   default https://eni-app-tutor.netlify.app/api/v1
  ENI_TUTOR_MODEL      default deepseek-flash
  ENI_TUTOR_API_KEY    optional bearer token for other OpenAI-compatible bases
"""
import argparse
import json
import os
import sys
import urllib.error
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(Path(__file__).resolve().parent))
import kb_retrieve  # noqa: E402

SYSTEM_PROMPT = ROOT / "distilled" / "tutor" / "SYSTEM_PROMPT.md"
DEFAULT_ENDPOINT = "https://eni-app-tutor.netlify.app/api/v1"


def compose(question: str, k: int = 6):
    system = SYSTEM_PROMPT.read_text(encoding="utf-8")
    hits = kb_retrieve.retrieve(question, k=k)
    context = kb_retrieve.format_context(hits)
    full_system = system + "\n\n" + context if context else system
    messages = [{"role": "system", "content": full_system},
                {"role": "user", "content": question}]
    return messages, hits


def ask(messages, endpoint: str, model: str, api_key: str = ""):
    url = endpoint.rstrip("/") + "/chat/completions"
    body = json.dumps({"model": model, "messages": messages, "stream": False}).encode()
    req = urllib.request.Request(url, data=body, method="POST",
                                 headers={"Content-Type": "application/json"})
    if api_key:
        req.add_header("Authorization", "Bearer " + api_key)
    try:
        with urllib.request.urlopen(req, timeout=180) as r:
            raw = r.read().decode("utf-8", "replace")
    except urllib.error.HTTPError as e:
        detail = e.read().decode("utf-8", "replace")[:500]
        raise SystemExit(f"HTTP {e.code}: {detail}")
    except Exception as e:  # noqa: BLE001
        raise SystemExit(f"request failed: {e}")
    try:
        j = json.loads(raw)
    except json.JSONDecodeError:
        return raw  # upsream streamed SSE or plain text
    if "error" in j and not j.get("choices"):
        raise SystemExit(f"endpoint error: {j['error']}")
    ch = j.get("choices", [{}])[0]
    msg = ch.get("message") or {}
    content = msg.get("content") or ch.get("text") or ""
    reasoning = msg.get("reasoning_content") or msg.get("reasoning") or ""
    return (f"[reasoning]\n{reasoning}\n\n" if reasoning else "") + content


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("cmd", choices=["retrieve", "prompt", "ask", "stats"])
    ap.add_argument("question", nargs="?")
    ap.add_argument("-k", type=int, default=6)
    ap.add_argument("--endpoint", default=os.environ.get("ENI_TUTOR_ENDPOINT", DEFAULT_ENDPOINT))
    ap.add_argument("--model", default=os.environ.get("ENI_TUTOR_MODEL", "deepseek-flash"))
    a = ap.parse_args()

    if a.cmd == "stats":
        D = kb_retrieve.data()
        print(json.dumps({"docs": len(D["docs"]), "chunks": len(D["chunks"]),
                          "terms": len(D.get("index", {})), "generated": D.get("generated")}))
        return
    if not a.question:
        ap.error("question required")

    if a.cmd == "retrieve":
        for h in kb_retrieve.retrieve(a.question, k=a.k):
            print(f"[{h['chunkId']}] {h['score']:.3f} {h['title']} — {h['heading']}\n    {h['preview']}\n")
        return

    messages, _hits = compose(a.question, k=a.k)
    if a.cmd == "prompt":
        print("=== SYSTEM ===\n" + messages[0]["content"])
        print("\n=== USER ===\n" + messages[1]["content"])
        return

    key = os.environ.get("ENI_TUTOR_API_KEY", "")
    print(ask(messages, a.endpoint, a.model, key))


if __name__ == "__main__":
    main()
