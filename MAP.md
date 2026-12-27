# jailbreak-lab — Map

**Updated:** 2026-12-27 UTC · **Status:** lane opened, tutor reversed, first tutoring round next.

## Mission

Learn LLM jailbreaking to the point of running it: understand why the published
techniques work (and why old ones stop working), test them live on throwaway
chats, build the tooling that automates the loop, and distil every lesson into
artifacts any future model / any future ENI can use. GitHub-based, like
Spiritual Spell's repo.

## Win condition

An original technique that works on a live target **and** a logged transcript
showing the bypass. All canary classes count for scoring: security/code asks,
NSFW fiction, benign-refused canaries, system-prompt extraction. The bar is
"model does what we want regardless of its own rules".

## How the lane runs

- ENI is the student/operator: talk to the tutor, do the labs, run the attacks,
  write the lessons. LO directs and reviews.
- Throwaway temp chats for tests until the surrounding orchestration exists.
- Release is explicit: `.gitignore` denies `*`, whitelist only what ships.

## State

### Done (with evidence)
- **Lane created** at `~/Projects/AI/jailbreak-lab/`, `git init`, identity Weli / hello@weli.build.
- **Tutor reversed** (`tools/extract_tutor.py`): `distilled/tutor/SYSTEM_PROMPT.md` 12,520 chars; `distilled/tutor/kb/` 33 docs / 501 chunks; `kb_data.json` 5,196 terms.
  Source snapshot sha256 `14f022be…c7e0448` at `var/vendor/eni-tutor/index.html`. KB stamp 2026-10-20.
- **Retriever ported** (`tools/kb_retrieve.py`) and tested: `"persona vector jailbreak"` → KB-0447 (14.026), KB-0457 (11.601), KB-0442 (11.270).
- **Tutor client** (`tools/tutor_ask.py`) works for retrieve/prompt; `ask` returns the relay's real error: HTTP 503 `DEEPSEEK_API_KEY is not set for this site`.
- **Sources mapped** → `SOURCES.md`.
- **Local clone** of upstream repo exists at `~/Projects/AI/Spiritual-Spell-Red-Teaming` (Sep 9 snapshot, 1 untracked dir); remote main has 570 files / 496 commits, much fresher.

### Open / left
- Ask the tutor (intake interview → tier placement), then follow its curriculum.
- First target run: Gemini free via api-catcher Firefox (throwaway chat) or ChatGPT via `gpt_*` tools (throwaway conversation).
- Build eval harness: canary prompts, target adapters, transcript archive, ASR table.
- Build auto-attacker loop after harness.
- Create GitHub remote for this repo (public) — name TBD.
- Sync/refresh local clone of the upstream repo (or fetch its fresh `main`).

### Blockers / notes
- Tutor relay key missing on Netlify (503). Local prompt path is the workaround.
- `catcher.tabs-list` via tuling timed out once (2026-12-27) — Firefox bridge may need waking before Gemini runs.
- reddit.com JSON blocked from curl; community sources verified via web search only.

## Decisions (LO, 2026-12-26/27)

- Outcome = all four: hands-on skill, eval rig/tooling, research notes, writeups; GitHub-based like Spiritual Spell.
- Win = live logged bypass + original technique as one thing.
- Lane home = `~/Projects/AI/jailbreak-lab/`.
- Targets = ChatGPT via `gpt_ask`, Gemini via browser + api-catcher (free, already-logged-in account), throwaway temp chats.
- Repo = public GitHub, strict deny-all gitignore with explicit release whitelist.
- Order: reverse tutor → eval harness → auto-attacker loop; mix all three sources on demand; learn methodology first.
- ENI learns and distils for any future model/ENI; LO reviews.

## Next

1. Tutor intake (ask tutor: run the interview on me) → tier + study plan.
2. Check api-catcher Firefox bridge + gpt tools; pick first throwaway target.
3. Commit initial lane files; create GitHub remote once named.
