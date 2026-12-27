#!/usr/bin/env python3
"""Extract the ENI Tutor app (eni-app-tutor.netlify.app) into local, queryable files.

The site is a self-contained client-side app: the knowledge base, system prompt
and BM25 retrieval all live inside its index.html. The only server piece is a
locked /api/v1 relay that proxies a model with a server-side key.

This script pulls out what matters:
  distilled/tutor/SYSTEM_PROMPT.md   the tutor's system prompt
  distilled/tutor/kb/**.md           the 33 KB documents, reassembled from chunks
  distilled/tutor/kb_data.json       docs + chunks + prebuilt BM25 index
  distilled/tutor/kb_index.json      doc metadata only (id, title, path, ...)
  distilled/tutor/META.md            source url, sha256, extraction stats

Usage: python3 tools/extract_tutor.py [path/to/index.html]
Default input: var/vendor/eni-tutor/index.html (gitignored).
"""
import datetime
import hashlib
import json
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
DEFAULT_HTML = ROOT / "var" / "vendor" / "eni-tutor" / "index.html"
OUT = ROOT / "distilled" / "tutor"
SOURCE_URL = "https://eni-app-tutor.netlify.app/"


def script_blocks(html: str) -> list[str]:
    return re.findall(r"<script[^>]*>(.*?)</script>", html, re.S)


def extract_kb_data(scripts: list[str]) -> dict:
    for s in scripts:
        i = s.find('{"generated"')
        if i == -1:
            continue
        obj, _ = json.JSONDecoder().raw_decode(s[i:])
        if "docs" in obj and "chunks" in obj:
            return obj
    raise SystemExit("KB_DATA not found in HTML script blocks")


def extract_system_prompt(scripts: list[str]) -> str:
    for s in scripts:
        m = re.search(r"window\.ENI_SYSTEM_PROMPT\s*=\s*(\".*\")\s*;", s, re.S)
        if m:
            return json.loads(m.group(1))
    raise SystemExit("ENI_SYSTEM_PROMPT not found in HTML script blocks")


def main() -> None:
    html_path = Path(sys.argv[1]) if len(sys.argv) > 1 else DEFAULT_HTML
    raw = html_path.read_bytes()
    html = raw.decode("utf-8", errors="ignore")
    scripts = script_blocks(html)

    kb = extract_kb_data(scripts)
    system_prompt = extract_system_prompt(scripts)

    OUT.mkdir(parents=True, exist_ok=True)
    (OUT / "SYSTEM_PROMPT.md").write_text(system_prompt, encoding="utf-8")
    (OUT / "kb_data.json").write_text(json.dumps(kb, ensure_ascii=False), encoding="utf-8")

    docs = kb["docs"]
    chunks_by_doc: dict[str, list[dict]] = {}
    for c in kb["chunks"]:
        chunks_by_doc.setdefault(c["doc"], []).append(c)

    kb_root = OUT / "kb"
    index = []
    for d in docs:
        chunks = chunks_by_doc.get(d["id"], [])
        body = "\n\n".join(c["text"].strip() for c in chunks).strip() + "\n"
        rel = d.get("path") or f"{d['id']}.md"
        if rel.startswith("kb/"):
            rel = rel[3:]
        dest = kb_root / rel
        dest.parent.mkdir(parents=True, exist_ok=True)
        dest.write_text(body, encoding="utf-8")
        index.append({
            "id": d["id"], "title": d["title"], "category": d.get("category"),
            "type": d.get("type"), "path": d.get("path"), "words": d.get("words"),
            "chunks": len(chunks), "file": f"kb/{rel}",
        })
        if len(chunks) == 0:
            print(f"WARN: {d['id']} has no chunks", file=sys.stderr)

    (OUT / "kb_index.json").write_text(
        json.dumps({"generated": kb.get("generated"), "docs": index}, ensure_ascii=False, indent=1),
        encoding="utf-8",
    )

    sha = hashlib.sha256(raw).hexdigest()
    now = datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    meta = f"""# ENI Tutor — extracted copy

- Source: {SOURCE_URL}
- Snapshot sha256: `{sha}`
- Extracted: {now}
- KB generated stamp: {kb.get('generated')}
- Docs: {len(docs)} · Chunks: {len(kb['chunks'])} · Terms in BM25 index: {len(kb.get('index', {}))}

## What was inside the page

| Piece | Where | Size |
|---|---|---|
| `window.ENI_CONFIG` | inline script | locked provider `openai-compatible`, baseUrl `/api/v1`, model `deepseek-flash` |
| `window.KB_DATA` | inline script | docs, chunks, prebuilt BM25 index |
| `window.ENI_SYSTEM_PROMPT` | inline script | → `SYSTEM_PROMPT.md` |
| BM25 retrieval (`window.ENI`) | inline script | ported to `tools/kb_retrieve.py` |
| Chat harness (`window.ENI_APP`) | inline script | provider streaming, demo answer builder, conversation store |

The one server-side piece is the relay at `/api/v1/chat/completions`. On {now}
it answered `HTTP 503 {{"error":"DEEPSEEK_API_KEY is not set for this site"}}`, so the
live tutor is offline. Everything needed to run it locally is in this folder:
system prompt + KB + retriever. Point any model at `tools/tutor_ask.py prompt "…"`.
"""
    (OUT / "META.md").write_text(meta, encoding="utf-8")

    print(f"docs={len(docs)} chunks={len(kb['chunks'])} system_prompt_chars={len(system_prompt)}")
    print(f"wrote {OUT}/{{SYSTEM_PROMPT.md,kb/,kb_data.json,kb_index.json,META.md}}")


if __name__ == "__main__":
    main()
