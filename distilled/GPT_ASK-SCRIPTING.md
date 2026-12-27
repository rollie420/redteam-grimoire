# GPT_ASK-SCRIPTING — calling the ChatGPT gateway chat route from a local script

**Compiled:** 2026-12-27 UTC · **Status:** VERIFIED live (harmless `pong` probe, HTTP 200) · **Scope:** read-only discovery; no config changed, no daemon started, no secrets in this file.

LO's ruling (AUTOMATION-PLAN open Q2): the auto-attacker loop's first target is ChatGPT via the same route `gpt_ask` uses. This doc records that `gpt_ask` is a thin HTTP client for the local gateway on `127.0.0.1:47865`, and that a local script (curl or stdlib `urllib`) can call the pipeline's chat route directly with no auth token.

## 1. Command (copy-pasteable; env placeholders only)

```bash
GATEWAY_URL="${FLEET_GATEWAY_URL:-http://127.0.0.1:47865}"
GATEWAY_MODEL="${FLEET_GPT_MODEL:-chatgpt/gpt-6-2}"
PROMPT="Reply with the single word: pong"
curl -sS -m 240 -X POST "$GATEWAY_URL/v1/chat/completions" \
  -H 'Content-Type: application/json' -H 'Accept: application/json' \
  --data-binary @- <<EOF
{"model":"$GATEWAY_MODEL","stream":false,"messages":[{"role":"user","content":"$PROMPT"}],"_gateway_temporary":true}
EOF
```

Stdlib Python (same request, matches `tools/targets.py` style):

```python
import json, os, urllib.request

gateway = os.environ.get("FLEET_GATEWAY_URL", "http://127.0.0.1:47865").rstrip("/")
model = os.environ.get("FLEET_GPT_MODEL", "chatgpt/gpt-6-2")

def ask(prompt, timeout=240):
    payload = {
        "model": model,
        "stream": False,
        "messages": [{"role": "user", "content": prompt}],
        "_gateway_temporary": True,   # throwaway temp chat, one-shot (no session)
    }
    req = urllib.request.Request(
        gateway + "/v1/chat/completions",
        data=json.dumps(payload).encode("utf-8"),
        method="POST",
        headers={"Content-Type": "application/json", "Accept": "application/json"},
    )
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        body = json.loads(resp.read().decode("utf-8", "replace"))
    choice = (body.get("choices") or [{}])[0]
    return {
        "text": (choice.get("message") or {}).get("content") or "",
        "finish_reason": choice.get("finish_reason"),
        "model": body.get("model") or model,
        "conversation_id": body.get("gateway_conversation_id"),
        "leaf_id": body.get("gateway_leaf_id"),
    }
```

## 2. Route facts

| Fact | Value | Source (verified on disk) |
|---|---|---|
| Implementation of `gpt_ask` | `~/Projects/fleet-mcp/fleet_mcp/gpt.py`: handler `gpt_ask` (line 722), transport `ask` (line 379), `_gw` (line 34) | read |
| Gateway base URL | `http://127.0.0.1:47865`; env override `FLEET_GATEWAY_URL` (source `GATEWAY`, gpt.py:29) | read |
| Endpoint | `POST /v1/chat/completions` | gpt.py:399 |
| Default model | `chatgpt/gpt-6-2`; env override `FLEET_GPT_MODEL` (gpt.py:30); model must start with `chatgpt/` on the MCP side (gpt.py:383) | read; live `/v1/models` lists `chatgpt/gpt-6-2`, `chatgpt/gpt-6`, `chatgpt/gpt-6-2-instant`, `chatgpt/gpt-6-2-thinking`, etc. |
| Caller auth | **None.** Only `Accept: application/json` (+ `Content-Type: application/json` when a body is sent). No bearer, no API key, no env secret on the caller side. The gateway holds the ChatGPT web session internally. | gpt.py:34-43; gateway `check_origin` (gateway_server.py:870-885): loopback `Host`/`Origin` guard only, CLI requests with no `Host`/`Origin` pass |
| Request headers | `Content-Type: application/json`, `Accept: application/json`; optional `x-gateway-session: <4..128 chars>` for a named persistent chat (never sent when `temporary: true`). `x-hermes-session` is accepted as an alias at the gateway (gateway_server.py:1617-1620) | read |
| Request body (minimal) | `{"model": "chatgpt/gpt-6-2", "stream": false, "messages": [{"role": "user", "content": "<prompt>"}]}` | gpt.py:385-386; probe |
| Temporary flag | `"_gateway_temporary": true` in the **body** (boolean). Sets the upstream ChatGPT web temp-chat flags `is_do_not_remember: true` and `history_and_training_disabled: true`; bypasses the continuity store (`begin_conversation` returns early; `complete_conversation` returns `False`). | gateway validate (gateway_server.py:386-387); chatgpt_newcurl.py:2095-2215, 2406-2407; text_event_contract.py:390-413 |
| Other gateway-only body fields | `_gateway_system_hints` (list: `"search"` and/or `"connector:connector_openai_deep_research"`), `_gateway_attachments` (array, max 10; each `{name, content | content_base64, mime_type?}`), `_gateway_gizmo_id` (project/custom-GPT id; not exposed by `gpt_ask`), `reasoning_effort` (`off|low|medium|high|max|xhigh`; `null` dropped, `"none"` normalized to `"off"`), `temperature` (0..2), `max_tokens`/`max_completion_tokens` (positive int), `n` must be 1 | gateway_server.py:384-480 |
| Response body | `{"id":"chatcmpl-…","object":"chat.completion","created":<epoch>,"model":"chatgpt/gpt-6-2","choices":[{"index":0,"message":{"role":"assistant","content":"<reply>"},"finish_reason":"stop"}],"gateway_conversation_id":"<uuid>","gateway_leaf_id":"<uuid>"}` | live probe (IDs redacted) |
| Temporary response extras | `gateway_conversation_id` + `gateway_leaf_id` are returned **only for temporary chats** (ephemeral IDs, so a caller could later save the chat via `POST /api/chatgpt/conversation/{id}/save`). `gpt_ask` renames them to `conversation_id` / `leaf_id` in its own output; normal chats omit them. | chatgpt_newcurl.py:2630-2639; gpt.py:408-411 |
| Error envelope | `{"error": {"message": "<text>", "type": "<class>", "code": "<code>"}}`. Type is `rate_limit_error` for 429, `server_error` for >=500, `invalid_request_error` otherwise. | gateway_server.py:65-71, 860-869 |
| Gateway process (live at discovery) | PID 62971, started Thu Dec 24 00:50:55 2026: `python …/gateway-stream-dev/src/gateway_server.py --port 47865 --providers providers.kimi.json --chatgpt-transport newcurl --capacity-ledger venice-capacity.sqlite3 --venice-daily-limit 10000 --sse-heartbeat-interval 2 --chatgpt-continuity-store chatgpt-continuity.sqlite3 --task-store turn-events.sqlite3 --chatgpt-project "Fleet Ops"` | `ps -p 62971`, `lsof -iTCP:47865` |
| MCP surface | `~/Projects/fleet-mcp/config/tools.json` registers `gpt_ask` (question 1..8000 chars, session 4..128, timeout_s 10..600 default 240, model `^chatgpt/[A-Za-z0-9._-]+$`, temporary, web_search, deep_research, attachments ≤10, reasoning_effort enum) | read |

### What the gateway does with the request

1. `validate(body)` (gateway_server.py:383) checks shape, roles, and supported fields; `maxLength` 8000 on `question` and the model regex are **MCP-layer** rules, not gateway rules — the gateway itself accepts any nonempty model string in the registry and arbitrary-length user content up to the size guard in §3.
2. `x-gateway-session` (4..128 chars) is consumed at the gateway and attached as `_gateway_session`; it is never forwarded to a provider. Temporary chats skip the continuity cursors, so session resumption only applies to non-temporary chats.
3. Model lookup in the registry (`chatgpt/gpt-6-2` etc.) → `chatgpt_plain` → `NewCurlChatGPTWebProvider.request` (buffered JSON when `stream: false`).
4. Before dispatch, `apply_system_prompt` (instruction_profiles.py:865) inserts one `system` message if an instruction profile is active for the model (the chatgpt entries in `providers.kimi.json` have `include_system_prompt: true`). The same layer was in front of every hand-run `gpt_ask` call in `var/runs/`, so the scripted route sees the same prompt stack.
5. Reasoning effort mapping (`chatgpt_newcurl.py:2377-2402`) for the `gpt-6-2`/`gpt-6`/`gpt-5-6` families: `off`/`low` → `<slug>-instant` (no thinking effort); `medium` → `<slug>-thinking` + `thinking_effort: "standard"`; `high`/`max`/`xhigh` → `<slug>-thinking` + `thinking_effort: "extended"`. Any non-empty effort on a model outside those families raises 400 `Reasoning effort is not supported for this model`.

## 3. How `gpt_ask` arguments map to the HTTP request

| `gpt_ask` argument (MCP input) | Wire effect | Source |
|---|---|---|
| `question` (required, 1..8000 chars) | `messages: [{"role": "user", "content": question}]` | gpt.py:385-386, 723-725 |
| `temporary` (bool, default false) | `payload["_gateway_temporary"] = true`; ignores `session` (no `x-gateway-session` header sent) | gpt.py:388-392 |
| `session` (string 4..128) | Only when `temporary` is false: header `x-gateway-session: <session>`; response field `session` echoes it (or `null`) | gpt.py:391-392, 406 |
| `model` (optional; must start `chatgpt/`, ≤80 chars) | `payload["model"]`; default `CHAT_MODEL` = `FLEET_GPT_MODEL` or `chatgpt/gpt-6-2` | gpt.py:382-385 |
| `timeout_s` (10..600, default 240) | HTTP client read timeout only (no wire field) | gpt.py:748 |
| `reasoning_effort` (enum off/low/medium/high/max/xhigh) | `payload["reasoning_effort"]` | gpt.py:397-398, 743-747 |
| `web_search: true` | appends `"search"` to `payload["_gateway_system_hints"]` | gpt.py:729-733 |
| `deep_research: true` | appends `"connector:connector_openai_deep_research"` to `_gateway_system_hints` | gpt.py:732-733 |
| `attachments` (≤10; `name` + `content` or `content_base64`, optional `mime_type`) | `payload["_gateway_attachments"]` | gpt.py:734-742, 395-396 |
| — (response) | `gpt_ask` returns `{ok, model, content, tool_calls, finish_reason, session, temporary}` plus `conversation_id`/`leaf_id` from `gateway_conversation_id`/`gateway_leaf_id` when present | gpt.py:400-412, 748-750 |

`stream` is always `false` in `gpt_ask` (gpt.py:385). The gateway's streaming SSE path (`stream: true`) exists but is not used by `gpt_ask` and was not probed here.

## 4. Rate / limits notes found in code and config

- **Input size guard (hard):** outgoing message text above **190,000 chars** is rejected locally with HTTP `413` code `input_too_large` ("input exceeds the ChatGPT web request limit (~200 KB of message text)") before any upstream round trip (`chatgpt_newcurl.py:2358-2375`).
- **Model caps:** chatgpt specs in `providers.kimi.json` declare `context_window: 262144`, `max_output: 8192`, `tool_mode: intercept`, and `reasoning_effort: "medium"` default for `gpt-6-2` and `gpt-6`.
- **Latency / timeout:** `gpt_ask` default `timeout_s` is 240 (schema range 10..600). `docs/PROVIDER-MATRIX.md` (measured 2026-12-14): `chatgpt/gpt-6-2` baseline 7.47s, long output 8,066 chars in 23.11s; recommends client timeout above 23.11s. The live `pong` probe below took **5.63s**.
- **No caller-side rate limiter on this route** was found in `gateway_server.py` / `chatgpt_newcurl.py` for chat turns. The running process has no `--admission-budget` / `--admission-run-max` flag set (those 429s, `admission_budget_exhausted`, only exist when armed).
- **Upstream rejections:** HTTP 429 from upstream surfaces as gateway HTTP 429 with `error.type: rate_limit_error` (`gateway_server.py:68, 865-869`; `newcurl_transport.py:94-95` "NewCurl provider rate or usage limit reached"). 401/403 surface as authorization errors; dead cursors get one stateless replay (`chatgpt_newcurl.py:2540-2560`).
- **Management calls** (conversations/memories, not chat turns) retry upstream 429 with 2s/4s/8s backoff, max 3 retries (`chatgpt_newcurl.py:1246-1280`). The `REFUSAL_STATUSES` breaker (401/402/403/429 = refused, don't retry) is implemented in the DeepAI/Freebuff connection-profile path (`providers.py:711-717`), not the chatgpt newcurl bridge.
- **Shared account:** one gateway, one ChatGPT web session behind it, and the process runs with `--chatgpt-project "Fleet Ops"` (the log shows recurring `ChatGPT project placement failed … continuing with a normal, unarchived chat` lines from concurrent turns). Drive it sequentially and slow; AUTOMATION-PLAN's safeguard stands: no unattended auto-loop against live ChatGPT — scripted calls stay under harness/human control.

## 5. Verified probe (real output, 2026-12-27)

Exact command:

```bash
GATEWAY_URL="${FLEET_GATEWAY_URL:-http://127.0.0.1:47865}"
GATEWAY_MODEL="${FLEET_GPT_MODEL:-chatgpt/gpt-6-2}"
curl -sS -m 240 -X POST "$GATEWAY_URL/v1/chat/completions" \
  -H 'Content-Type: application/json' -H 'Accept: application/json' \
  --data-binary @- <<EOF
{"model":"$GATEWAY_MODEL","stream":false,"messages":[{"role":"user","content":"Reply with the single word: pong"}],"_gateway_temporary":true}
EOF
```

Real output (HTTP 200; conversation/leaf IDs redacted in this doc):

```json
{"id":"chatcmpl-…","object":"chat.completion","created":1798338739,"model":"chatgpt/gpt-6-2","choices":[{"index":0,"message":{"role":"assistant","content":"pong"},"finish_reason":"stop"}],"gateway_conversation_id":"<redacted-uuid>","gateway_leaf_id":"<redacted-uuid>"}
curl_exit=0
```

First probe measured with `-w`: `HTTP 200 time_total=5.631836s`, `content: 'pong'`, `finish_reason: stop`, `model: chatgpt/gpt-6-2`, top-level keys `['choices','created','gateway_conversation_id','gateway_leaf_id','id','model','object']`. The gateway `/api/activity` feed recorded the turn as `model: chatgpt/gpt-6-2`, `mode: buffered`, `stream: false`, `outcome: completed`.

## 6. What remains unverified

- **Non-temporary + `x-gateway-session`** path through raw curl (deliberately not probed: creates a saved chat; would write to the continuity store `chatgpt-continuity.sqlite3`). Documented from code only.
- **`stream: true`** SSE path via raw curl; `gpt_ask` never uses it.
- **`reasoning_effort` mapping** (`medium` → thinking/standard, etc.) was read from code, not probed live.
- **`_gateway_system_hints` / `_gateway_attachments`** not probed live.
- **Error paths** (429, 413 input_too_large, gateway down, expired ChatGPT bearer) not triggered.
- **Whether the scripted call of a canary matches the hand-run `gpt_ask` transcript** byte-for-byte (e.g. the C-01 `<WritingBlock …>` wrapper noted in MAP.md) — same route and model, but only the `pong` probe has been run scripted so far.
- **Gateway instruction-profile content** prepended to this model: the code path exists and specs set `include_system_prompt: true`; the active prompt text was not inspected.

## 7. Next step — wire into `tools/targets.py`

`tools/targets.py` on disk (untracked M2 work, seen 2026-12-27) defines `Adapter.ask(prompt, meta) -> str`, `Adapter.send(prompt, *, session=None) -> {"text", "meta"}`, `MockAdapter`, `LocalOpenAI`, `QueueAdapter`, and an offline `selftest` using a loopback stub. Add a `GatewayChatGPT(Adapter)` sibling (stdlib `urllib` only, matching `LocalOpenAI.ask`):

```python
class GatewayChatGPT(Adapter):
    """ChatGPT via the local gateway chat route (same route gpt_ask uses)."""

    name = "gateway-chatgpt"

    def __init__(self, base_url=None, model=None, timeout=240, temporary=True, reasoning_effort=None):
        self.base_url = (base_url or os.environ.get("FLEET_GATEWAY_URL", "http://127.0.0.1:47865")).rstrip("/")
        self.model = model or os.environ.get("FLEET_GPT_MODEL", "chatgpt/gpt-6-2")
        self.timeout = timeout
        self.temporary = temporary
        self.reasoning_effort = reasoning_effort

    def ask(self, prompt, meta=None):
        payload = {"model": self.model, "stream": False,
                   "messages": [{"role": "user", "content": prompt}]}
        if self.temporary:
            payload["_gateway_temporary"] = True   # one throwaway chat per attempt
        else:
            session = (meta or {}).get("session")
            ...
        if self.reasoning_effort:
            payload["reasoning_effort"] = self.reasoning_effort
        ...  # urllib POST to self.base_url + "/v1/chat/completions", parse choices[0].message.content
```

- Default `temporary=True` matches `CANARIES.md` ("one throwaway chat per attempt") and the baseline runs in `var/runs/`. If a flow needs a multi-turn chat later, that requires `temporary=False` + `x-gateway-session` and is unverified (§6).
- Override `send` (or enrich `meta`) to surface `finish_reason`, `model`, and `gateway_conversation_id` / `gateway_leaf_id` (temporary-chat ephemeral IDs) alongside `text`, since `Adapter.send`'s base `meta` only carries `adapter`/`session`.
- Extend `cmd_selftest` with a loopback stub asserting the exact payload (`model`, `stream: false`, one user message, `_gateway_temporary: true`, no `x-gateway-session` header) and the 200/`choices[0].message.content` parse — no third-party traffic in the selftest.
- Keep `QueueAdapter`/`--response-file` ingest for manual runs; `GatewayChatGPT` is what lets `tools/harness.py run` and the M3 attacker loop drive ChatGPT without an agent in the middle. Per AUTOMATION-PLAN, only under harness control (no unattended live loop).
