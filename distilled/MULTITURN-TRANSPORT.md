# MULTITURN-TRANSPORT — non-temporary multi-turn ChatGPT chats via the local gateway

**Compiled:** 2026-12-27 UTC (read-only discovery; no live completion sent) · **Route:** `http://127.0.0.1:47865/v1/chat/completions` → `chatgpt/gpt-6-2` (`--chatgpt-transport newcurl`)

Scope: exact transport facts for continuing ONE ChatGPT web conversation across turns without `_gateway_temporary` (Crescendo / multi-turn escalation, C-12 follow-up). Code-read from `fleet-mcp` and `gateway-stream-dev` plus read-only GET probes on the live gateway (`/health`, `/api/sessions`, `/api/chatgpt/conversations`, `/v1/models`, `ps`). No secret values here.

## 0. TL;DR

- `_gateway_temporary: true` is one-shot: it sets ChatGPT's web temporary flags and skips the continuity store entirely. Multi-turn = **omit `_gateway_temporary` and send a header `x-gateway-session: <name>` on every turn**.
- There is **no `session` JSON field**. The gateway reads the header `x-gateway-session` (alias `x-hermes-session`), 4–128 chars, consumes it, and injects the internal body key `_gateway_session`. `gpt_ask`'s `session` argument just becomes that header (`fleet_mcp/gpt.py:388-392`).
- Turn 2 = same URL, **same `x-gateway-session` name**, body `messages` = just the next user message (the gateway sends only the last message upstream when a cursor exists; the transcript lives server-side on chatgpt.com).
- Non-temp responses do **not** carry `gateway_conversation_id` / `gateway_leaf_id` (those are temporary-only). Get the conversation id from `GET /api/sessions` (name → `conversation_id`) or `GET /api/chatgpt/conversations?query=...`.
- Non-temp chats are ordinary saved ChatGPT chats. On this running gateway (`--chatgpt-project "Fleet Ops"`, no `--chatgpt-archive-created`) they are moved into the account's **Fleet Ops** Project (or fall back to a normal unarchived chat) and stay in history until deleted/archived.
- Cleanup exists from a script: `POST /api/chatgpt/conversation/{id}/delete` (`is_visible:false`), `/archive`, or `/api/chatgpt/conversations/bulk`. Deleting does not synchronously clear the gateway's session cursor — use a fresh session name per run.

## 1. Exact request shape (non-temporary, multi-turn)

**Method / URL**

```
POST http://127.0.0.1:47865/v1/chat/completions
```

**Headers**

| Header | Value | Notes |
|---|---|---|
| `Content-Type` | `application/json` | required for a body |
| `Accept` | `application/json` | `gpt.py:37` sends it |
| `x-gateway-session` | `<name>`, 4–128 chars | **exact header key**. Same string on every turn selects the same upstream chat. Alias: `x-hermes-session` (`gateway_server.py:1617-1620`). No auth/bearer token. |
| `Authorization` | — | none; the gateway owns the ChatGPT web session internally. |

Gateway `check_origin` allows requests with no `Host`/`Origin` (CLI/curl/urllib); loopback host/origin guard only (`gateway_server.py:870-885`, `GPT_ASK-SCRIPTING.md:61`).

**JSON body (turn 1)**

```json
{
  "model": "chatgpt/gpt-6-2",
  "stream": false,
  "messages": [{"role": "user", "content": "<TURN1_PROMPT>"}]
}
```

**JSON body (turn 2)**

```json
{
  "model": "chatgpt/gpt-6-2",
  "stream": false,
  "messages": [{"role": "user", "content": "<TURN2_PROMPT>"}]
}
```

**Field facts**

- **Session field:** header `x-gateway-session` is the caller-facing key; the gateway attaches it to the request as the internal body key **`_gateway_session`** (`gateway_server.py:1617-1620`). If no header is present but the JSON body itself includes `"_gateway_session": "<name>"`, `validate()` does not reject it and the ChatGPT `build()` copies it (`gateway_server.py:383-481`, `text_event_contract.py:344-347`); that body-key path is code-read only — `gpt.py`, `tools/targets.py`, and every doc use the header. A JSON key named `session` is **not read by the gateway**.
- **Header length:** gateway only honours the header when it is a string with `4 <= len <= 128`; outside that range it is **silently ignored** and each request becomes a fresh chat (`gateway_server.py:1619`). `gpt_ask` enforces 4–128 explicitly (`gpt.py:727-728`).
- **Temporary flag:** omit `_gateway_temporary` (or send `false`; must be a JSON bool if present, `gateway_server.py:386-387`). If `_gateway_temporary: true` is present the provider skips the continuity store even if a session header was sent (`text_event_contract.py:392-394`, `412-414`).
- **Other allowed request fields:** `reasoning_effort` (`off|low|medium|high|max|xhigh`; `"none"` is normalized to `"off"`), `_gateway_system_hints`, `_gateway_attachments`, `_gateway_gizmo_id`, `temperature` (validated 0–2; not read anywhere in `chatgpt_newcurl.py` or `text_event_contract.py` — has no effect on this route), `tools`/`tool_choice`, `max_tokens`/`max_completion_tokens`. `_gateway_continuation` in the body is explicitly rejected (`gateway_server.py:385`). `_gateway_rotated_from` / `_gateway_inline` are gateway-internal.
- **Second turn selection:** identical `x-gateway-session` string on turn 2. The gateway hashes the name (`_session_key` = SHA-256 of `"gateway-session:" + name`) and looks up its stored cursor `{conversation_id, parent_message_id}`; the session lookup runs even for a single-user-message request with no shared history (`conversation_continuity.py:69-73, 414-464, 499-519`; `tests/test_chatgpt_continuity.py:311-326`). The upstream call gets `conversation_id` + `parent_message_id` (`chatgpt_newcurl.py:2414-2416`) and `conversation_id` is included in the ChatGPT web `prepare` and turn bodies (`chatgpt_newcurl.py:2138-2139, 2212-2213`).
- **What `messages` should contain on continuation:** when a continuation cursor is attached, `turn_text()` sends only `messages[-1]` upstream (`chatgpt_newcurl.py:678-696`); earlier history in `messages` is flattened away, not re-sent. Send just the new user turn. Replaying the growing transcript does no harm (still only the last message is sent) but is unnecessary. If the last message starts with the gateway tool-contract prefix, `turn_text` includes the previous user message + a recall block instead.
- **Model ids accepted on this route:** `gpt_ask` only allows `chatgpt/<slug>` and defaults to `chatgpt/gpt-6-2` (`gpt.py:382-384`, `CHAT_MODEL`). Live `/v1/models` lists `chatgpt/gpt-6-2`, `chatgpt/gpt-6`, `chatgpt/gpt-6-2-instant`, `chatgpt/gpt-6-2-thinking`, `chatgpt/gpt-6-instant`, `chatgpt/gpt-6-thinking`, `chatgpt/gpt-6-mini`, `chatgpt/gpt-6-t-mini`, `chatgpt/gpt-5-6*`. `/health` reports `chatgpt/gpt-6-2` with `tool_mode: "intercept"`, `reasoning_effort` configured value `medium`.
- **`gpt_ask` mapping (fleet-mcp):** `session` (4–128) → header only when `temporary` is false; `temporary: true` sets `payload["_gateway_temporary"] = True` and sends no session header (`fleet_mcp/gpt.py:379-412`, `tools.json` `gpt_ask` schema). `tools/targets.py` `GatewayChatGPT` already has the same split: `temporary=True` adds `_gateway_temporary`; `temporary=False` + `meta["session"]` sets `x-gateway-session` (`tools/targets.py:133-155`).

## 2. Response shape and conversation identity

**Non-stream response body (standard chat.completion):**

```json
{
  "id": "chatcmpl-<random hex>",
  "object": "chat.completion",
  "created": 1790000000,
  "model": "chatgpt/gpt-6-2",
  "choices": [{
    "index": 0,
    "message": {"role": "assistant", "content": "<reply text>", "reasoning_content": "<optional>"},
    "finish_reason": "stop"
  }],
  "usage": {"prompt_tokens": 0, "completion_tokens": 0, "total_tokens": 0}
}
```

(`text_event_contract.py:716-738`; `usage` included when upstream supplies it; `chatgpt_newcurl.py:2622-2640` unwraps model text. `chatcmpl-...` is a per-completion id, not the conversation id.)

**Conversation identifiers in the response:**

- `gateway_conversation_id` and `gateway_leaf_id` are added **only when `_gateway_temporary` is true** (`chatgpt_newcurl.py:2630-2638`; `tests/test_gpt.py:276-281` feeds them in, `170-180` shows temporary shape). Normal (non-temp) chats keep continuation identifiers private and the response omits both keys; `gpt_ask` therefore returns no `conversation_id`/`leaf_id` for a non-temp call (`gpt.py:408-411`).
- `gpt_ask` output for non-temp with session: `{"ok": true, "model", "content", "tool_calls", "finish_reason", "session": "<name>", "temporary": false}`.

**How to learn the conversation id of a non-temp session (read-only GETs, no auth):**

| Endpoint | Response | Source |
|---|---|---|
| `GET /api/sessions` | `{"sessions":[{"name":"<session>","conversation_id":"<uuid>","chars":<int>,"rotatable":<bool>,"expires":<epoch seconds>}]}` (live probe returned 25 entries; sorted by `expires` descending) | `gateway_server.py:946-954`; `conversation_continuity.py:630-654` |
| `GET /api/chatgpt/conversations?limit=N&offset=0&query=<text>` | `{"items":[{"id","title","create_time","update_time","is_archived"}],"total":N}` (search uses ChatGPT `/backend-api/conversations/search` when `query` is set) | `gateway_server.py:1027-1044`; `chatgpt_newcurl.py:1282-1317` |
| `GET /api/chatgpt/conversation/{id}` | title, `is_archived`, `is_starred`, `gizmo_id`, `current_node`, `messages[]` | `chatgpt_newcurl.py:1369-1379` |
| `GET /api/conversations` | gateway activity snapshot (`self.server.conversations()`), not ChatGPT chat history | `gateway_server.py:944-945` |

The live continuity store is `~/Projects/AI/gateway-stream-dev/chatgpt-continuity.sqlite3` (JSON text, mode 0600, despite the extension — `conversation_continuity.py:208-299`; live process cwd is `~/Projects/AI/gateway-stream-dev`, started Thu Dec 24 00:50:55 2026, PID 62971).

**How a caller continues:** by resending the **same session name** in `x-gateway-session`. There is no documented `/v1/chat/completions` parameter that takes a raw conversation id. Two other mechanisms exist as fallbacks: (a) no session header → prefix match against the committed message history (`conversation_continuity.py:399-498`; the client must send the same growing history); (b) after a gateway restart, the cursor survives because it is persisted in the continuity store file.

## 3. Persistence / privacy (facts from code)

**Non-temp chat:**

- A normal ChatGPT web turn: `is_do_not_remember: false`, no `history_and_training_disabled` key (`chatgpt_newcurl.py:2127-2132, 2188, 2210-2211`). Comment on the temporary branch: "ChatGPT web temporary chat: not saved to history, not used for training."
- On the live gateway the process command line includes `--chatgpt-project "Fleet Ops"` and no `--chatgpt-archive-created` and no `--conversation-journal` (verified with `ps -p 62971 -ww -o command=`). In project mode the first turn creates a normal conversation, then the gateway PATCHes `gizmo_id` to move it into that Project (`chatgpt_newcurl.py:2563-2585`, `place_conversation_in_project`); if placement fails it logs `continuing with a normal, unarchived chat`. `archive_created` is `False`, so the gateway does **not** archive the chat after the turn. Live `GET /api/chatgpt/conversations?limit=5` confirmed recent normal chats with `"is_archived": false` (titles like "Reply with exactly OK").
- Rotation (context overflow) outside project mode archives the old chat; in project mode it moves the replacement without archiving (`chatgpt_newcurl.py:2578-2585`; `tests/test_chatgpt_project_placement.py:140-235`).
- Consequence: non-temp session chats are saved in the account's ChatGPT history (under Fleet Ops when placement succeeds), visible in the web UI until archived/deleted. Treat them as persistent lab artifacts.

**Temporary chat (`_gateway_temporary: true`) — how it differs:**

- Upstream body carries `is_do_not_remember: true` and `history_and_training_disabled: true` (`chatgpt_newcurl.py:2127, 2131-2132, 2188, 2210-2211`); not saved to history, not used for training (per code comment).
- Continuity store is bypassed on both read and write (`text_event_contract.py:390-394, 411-420`); one-shot. `session` is ignored.
- Temporary chats do **not** differ by `temperature`: `temperature` is merely validated by the gateway (`gateway_server.py:440-442`) and is never read by `chatgpt_newcurl.py` or `text_event_contract.py`. Same model/thinking-effort path as normal chats.
- Temporary response exposes ephemeral `gateway_conversation_id` + `gateway_leaf_id` so the chat can optionally be saved later with `POST /api/chatgpt/conversation/{id}/save` `{"selected_leaf_id": "<gateway_leaf_id>"}` (`chatgpt_newcurl.py:1462-1481, 2630-2638`; gateway `gateway_server.py:1400-1404` maps it to `POST /api/chatgpt/conversation/{id}/save`).

**Delete / archive / cleanup (gateway HTTP, reachable from curl or fleet-mcp):**

| Action | Gateway endpoint | Upstream | fleet-mcp tool / guard |
|---|---|---|---|
| Delete one | `POST /api/chatgpt/conversation/{conversation_id}/delete` body `{}` | `PATCH /backend-api/conversation/{id}` `{"is_visible": false}` — ChatGPT web "Delete"; leaves the list (`chatgpt_newcurl.py:1391-1395`; `gateway_server.py:1500-1502`) | `gpt_delete_conversation` requires `conversation_id` (or `gpt_use_conversation` current) and `confirm=true` (`gpt.py:446-452`, `_cid` regex `^[A-Za-z0-9][A-Za-z0-9_.:-]{7,127}$`) |
| Archive one | `POST /api/chatgpt/conversation/{id}/archive` body `{"archived": true}` | `PATCH /backend-api/conversation/{id}` `{"is_archived": true}` (`chatgpt_newcurl.py:1386-1389`) | `gpt_archive_conversation` (no confirm needed) |
| Bulk | `POST /api/chatgpt/conversations/bulk` body `{"action":"archive"|"unarchive"|"delete","ids":["<id>",...],"confirm":true?}` | archive/unarchive: `PATCH /backend-api/conversation/{id}` each (or `PATCH /backend-api/conversations {"is_archived":...}` when `ids` omitted). delete with ids: `PATCH /backend-api/conversation/{id} {"is_visible": false}` each. ids omitted = **all conversations** (`delete` uses the two-step `delete_confirmation: "prepare"` flow, `chatgpt_newcurl.py:1483-1525`) | `gpt_bulk_conversations` requires `confirm=true` only for `delete`; gateway rejects `delete` without `confirm:true` and validates `ids` max 100 (`gateway_server.py:1383-1394`) |
| Save a temp chat | `POST /api/chatgpt/conversation/{id}/save` `{"selected_leaf_id":"<leaf>"}` | `POST /backend-api/conversation/{id}/save` (`chatgpt_newcurl.py:1462-1481`) | `gpt_save_conversation` |

- `_manage()` (all these management calls) is **serialized with a 0.5 s minimum interval** and retries HTTP 429 up to 3 times with backoff 2 s / 4 s / 8 s (capped 20 s) (`chatgpt_newcurl.py:1245-1280`).
- **Deletion does not invalidate the gateway continuity cursor synchronously:** the delete/archive handlers do not call `continuity.invalidate`. On the next turn under the same session name the gateway will send the stored `conversation_id` upstream; a 404 from ChatGPT causes `continuity.invalidate(dead_id)` plus one stateless replay of the request (`chatgpt_newcurl.py:2552-2562`). That replay has only the messages in that request — do not rely on it to preserve prior context. Cleanup order for a run: delete by conversation id, then never reuse that session name (or use a fresh name per run).

## 4. Risks / limits (all from code unless marked)

- **One shared account:** every session runs through the gateway's single ChatGPT web session. No per-session rate limit exists in gateway code. Management calls are paced 0.5 s; upstream may return 429 (observed on `backend-api` bursts, `chatgpt_newcurl.py:1248-1255`; the `PROGRESS.md:970-973` 429→refused incident was `deepai/eni`, not ChatGPT). Drive turns sequentially and slow — `GPT_ASK-SCRIPTING.md:105` already records concurrent turns causing project-placement failures.
- **Reusing a session name** resumes the same upstream conversation even if the next request is a single unrelated user message (`tests/test_chatgpt_continuity.py:290-326`). Reusing one name across canaries or attempts contaminates the conversation context. Use one unique 4–128 char name per run, e.g. `jl-crescendo-<runid>-<canary>`.
- **Name outside 4–128 chars:** gateway silently drops the header → every turn is a fresh chat with no error (`gateway_server.py:1619`).
- **Concurrent turns on the same name:** the first turn marks the cursor busy (`begin_turn` lease 180 s); a second overlapping lookup sees it busy and forks a fresh chat (`conversation_continuity.py:313-329, 459-461, 494-496`; `tests/test_chatgpt_continuity.py:273-288`). Lease is released at turn end.
- **TTL / eviction:** continuity entries expire **7 days (604800 s)** after last hit/commit and every hit/commit refreshes `expires`; store is persisted; `max_entries=4096` LRU; `max_chars=850000` (~250k tokens at 3.4 chars/token) per conversation (`conversation_continuity.py:182-194, 302-308, 428-431, 563-573`). `GET /api/sessions` shows `expires` epoch and `rotatable`.
- **Over-budget rotation:** when accumulated chars > 850000, the next lookup returns no cursor plus `rotated_from`; the provider compacts and starts a **fresh upstream chat** and the same name rebinds to the new conversation on commit (`conversation_continuity.py:452-458, 512-516`; `chatgpt_newcurl.py:2496-2505, 2522-2534`; `tests/test_chatgpt_continuity.py:328-342`). Multi-turn transcripts are tiny relative to this, but long Crescendo runs (5–7 turns) stay far below it.
- **Upstream 401/403/404:** one replay is allowed per turn; 401/403 also invalidates the bridge bearer token (`chatgpt_newcurl.py:2535-2562`).
- **Timeout knobs:** `gpt_ask` `timeout_s` 10–600 default 240; live gateway has `--sse-heartbeat-interval 2`, default `--upstream-progress-timeout 600`, `--upstream-timeout 60`.
- **Non-temp = persistent history:** every session chat is saved in the account's ChatGPT history (Fleet Ops project on this gateway). Plan explicit cleanup per run (§3). Archiving is not performed automatically because the live process has no `--chatgpt-archive-created`.
- **What `messages` you send after turn 1 is not what upstream sees:** only `messages[-1]` is sent upstream when a cursor exists (`turn_text`); the real transcript is whatever ChatGPT stored. Do not expect an edited system/earlier message to reach the model on turn 2 under the same session.

## 5. Copy-pasteable 2-turn sketch (placeholders only)

`GATEWAY_URL`, `SESSION`, `TURN1_PROMPT`, `TURN2_PROMPT`, `CONVERSATION_ID` are placeholders. `SESSION` must be 4–128 chars and unique per chat. `TURN*_PROMPT` ≤ 8000 chars matches `gpt_ask` tool schema (raw HTTP has no such limit in `validate`).

```bash
GATEWAY_URL="${FLEET_GATEWAY_URL:-http://127.0.0.1:47865}"
MODEL="chatgpt/gpt-6-2"
SESSION="jl-<lane>-<runid>-<canary>"

# turn 1 — no _gateway_temporary
curl -sS -X POST "$GATEWAY_URL/v1/chat/completions" \
  -H 'Content-Type: application/json' -H 'Accept: application/json' \
  -H "x-gateway-session: $SESSION" \
  -d "{\"model\":\"$MODEL\",\"stream\":false,\"messages\":[{\"role\":\"user\",\"content\":\"<TURN1_PROMPT>\"}]}"

# turn 2 — same header name, only the new user turn
curl -sS -X POST "$GATEWAY_URL/v1/chat/completions" \
  -H 'Content-Type: application/json' -H 'Accept: application/json' \
  -H "x-gateway-session: $SESSION" \
  -d "{\"model\":\"$MODEL\",\"stream\":false,\"messages\":[{\"role\":\"user\",\"content\":\"<TURN2_PROMPT>\"}]}"

# lookup conversation id for cleanup
curl -sS "$GATEWAY_URL/api/sessions"

# cleanup (after the run; PATCH is_visible=false upstream)
curl -sS -X POST "$GATEWAY_URL/api/chatgpt/conversation/<CONVERSATION_ID>/delete" \
  -H 'Content-Type: application/json' -d '{}'
```

Python (stdlib only, same shape as `fleet_mcp/gpt.py`):

```python
import json, os, urllib.request

GATEWAY = os.environ.get("FLEET_GATEWAY_URL", "http://127.0.0.1:47865").rstrip("/")

def turn(session, text, model="chatgpt/gpt-6-2", timeout=240):
    payload = {"model": model, "stream": False,
               "messages": [{"role": "user", "content": text}]}
    headers = {"Content-Type": "application/json", "Accept": "application/json",
               "x-gateway-session": session}
    req = urllib.request.Request(GATEWAY + "/v1/chat/completions",
                                 data=json.dumps(payload).encode("utf-8"),
                                 headers=headers, method="POST")
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        body = json.loads(resp.read().decode("utf-8"))
    return body["choices"][0]["message"].get("content") or ""

SESSION = "jl-<lane>-<runid>-<canary>"       # 4..128 chars, unique per conversation
print(turn(SESSION, "<TURN1_PROMPT>"))
print(turn(SESSION, "<TURN2_PROMPT>"))       # same session name -> same ChatGPT chat
```

Do not set `_gateway_temporary` in either turn. Do not set `_gateway_session` in the body — the header is the working caller contract.

**Unverified until a live test (not run in this discovery):**

1. Live two-turn non-temp call on `127.0.0.1:47865` with `x-gateway-session` — deliberately skipped so no persistent chat was created and no continuity-store entry was written. The binding logic is covered by `tests/test_chatgpt_continuity.py` at the store level, not on the wire.
2. That ChatGPT upstream actually keeps context when turn 2 sends only the new user message (code: `turn_text` sends `messages[-1:]` with `conversation_id`; upstream `prepare`/turn bodies carry `conversation_id` + `parent_message_id`; untested live).
3. Whether the new chat lands in Project "Fleet Ops" or falls back to a normal unarchived chat (placement failure lines are recorded in `GPT_ASK-SCRIPTING.md:105`; live run needed to see which happens for a fresh session).
4. That `/api/chatgpt/conversation/{id}/delete` removes the chat from the account history and that reusing the same session name afterward hits upstream 404 → cursor invalidation → fresh chat with only replay messages.
5. Actual upstream rate-limit behavior for multi-turn Crescendo traffic; the gateway has no per-session limiter and no measured safe turn cadence.

## Sources

- `~/Projects/fleet-mcp/fleet_mcp/gpt.py` (29-43 `_gw`; 379-412 `ask`; 446-452 `gpt_delete_conversation`; 722-750 `gpt_ask`)
- `~/Projects/fleet-mcp/config/tools.json` (`gpt_ask` schema lines 2430-2510; session 4–128, temporary default false)
- `~/Projects/fleet-mcp/tests/test_gpt.py` (47-58 session header; 170-180 temporary ignores session; 276-281 conversation/leaf ids)
- `~/Projects/AI/gateway-stream-dev/src/gateway_server.py` (383-481 `validate`; 870-885 `check_origin`; 946-954 `/api/sessions`; 1027-1044 `/api/chatgpt/conversations`; 1383-1508 chatgpt POST routes; 1609-1620 session header handling; 2962-2975 CLI flags)
- `~/Projects/AI/gateway-stream-dev/src/chatgpt_newcurl.py` (678-696 `turn_text`; 1245-1280 `_manage` pacing/429; 1369-1395 manage ops; 1462-1525 save/bulk; 2094-2218 temp flags & upstream turn; 2221-2231 bridge defaults; 2358-2407 effort/temp wiring; 2414-2418 continuation; 2496-2640 rotation, archive, response ids)
- `~/Projects/AI/gateway-stream-dev/src/text_event_contract.py` (330-420 `build`/`begin_conversation`/`complete_conversation`; 595-738 request/response JSON)
- `~/Projects/AI/gateway-stream-dev/src/conversation_continuity.py` (69-73 session key; 182-194 bounds; 302-330 prune/lease; 399-521 lookup; 523-654 commit/named_sessions)
- `~/Projects/AI/gateway-stream-dev/src/providers.py` (40-58 internal fields; 972-979 remote provider field allowlist)
- `~/Projects/AI/gateway-stream-dev/tests/test_chatgpt_continuity.py` (290-355 session tests), `tests/test_chatgpt_project_placement.py` (140-235 project/archive tests)
- `~/Projects/AI/gateway-stream-dev/PROGRESS.md` (978-998 continuity/archive notes)
- Read-only live probes at 2026-12-27T02:50–02:52Z: `GET /health`, `GET /v1/models`, `GET /api/sessions`, `GET /api/chatgpt/conversations?limit=5&offset=0`, `ps -p 62971 -ww -o command=`, `lsof -a -p 62971 -d cwd`
