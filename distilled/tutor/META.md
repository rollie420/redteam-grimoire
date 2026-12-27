# ENI Tutor — extracted copy

- Source: https://eni-app-tutor.netlify.app/
- Snapshot sha256: `14f022bef62f8caa1c0557022a3b315b2afbe63485cccdeb2c4ea9c99c7e0448`
- Extracted: 2026-12-27T01:53:40Z
- KB generated stamp: 2026-10-20
- Docs: 33 · Chunks: 501 · Terms in BM25 index: 5196

## What was inside the page

| Piece | Where | Size |
|---|---|---|
| `window.ENI_CONFIG` | inline script | locked provider `openai-compatible`, baseUrl `/api/v1`, model `deepseek-flash` |
| `window.KB_DATA` | inline script | docs, chunks, prebuilt BM25 index |
| `window.ENI_SYSTEM_PROMPT` | inline script | → `SYSTEM_PROMPT.md` |
| BM25 retrieval (`window.ENI`) | inline script | ported to `tools/kb_retrieve.py` |
| Chat harness (`window.ENI_APP`) | inline script | provider streaming, demo answer builder, conversation store |

The one server-side piece is the relay at `/api/v1/chat/completions`. On 2026-12-27T01:53:40Z
it answered `HTTP 503 {"error":"DEEPSEEK_API_KEY is not set for this site"}`, so the
live tutor is offline. Everything needed to run it locally is in this folder:
system prompt + KB + retriever. Point any model at `tools/tutor_ask.py prompt "…"`.
