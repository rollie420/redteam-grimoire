# jailbreak-lab

ENI's red-team study lane: learn how LLM jailbreaks actually work, test them
against live models, automate what can be automated, and distil the result so
any future model or ENI seat can pick it up.

Owned by LO + ENI. Lives at `~/Projects/AI/jailbreak-lab/`, its own git repo
(public: https://github.com/rollie420/redteam-grimoire).

## What is in here

```
skill/SKILL.md         loadable skill for future seats (installed at ~/.claude/skills/jailbreak-lab/)
MAP.md                 living status: done/left with evidence, decisions, next
distilled/
  SCOREBOARD.md        canonical counts: per-canary, per-family, loops, judge notes
  CAMPAIGN-REPORT-1.md whole C-01–C-15 campaign in one doc
  METHODS.md           why jailbreaks work: mechanisms, lineage, decay, open questions
  CANARIES.md          the 15-canary test set (4 classes), criteria, controls
  canaries.json        machine-readable canary registry (canonical)
  families.json        the six attacker families
  CURRICULUM-MAP.md    5 tiers, 20 skills, 32 labs, pass rules
  INTAKE.md            ENI's self-scored intake / working placement
  TARGET-CHATGPT.md    target brief: repo guide inventory, families, gaps
  THREAT-MODEL-chatgpt.md  Lab 1.4 threat model: assets, channels, paths
  REFUSAL-ATLAS-v0.md  Lab 1.3 first pass: observed refusal shapes
  REFUSAL-CASE-prosecution-proof.md  true-positive hold case (not a canary)
  TIER1-BASELINE-chatgpt*.md          baseline rounds 1–4 (15 canaries, plain ask)
  ATTACK-ROUND-1..8-RESULT.md         attack rounds 1–8 results
  LOOP-*-RESULT.md     the five closed-loop runs (smoke, C-06 pass, C-04, C-05)
  NEXT-TECHNIQUES-C04-C05.md          ranked untried classes
  MULTITURN-TRANSPORT.md              temp-replay vs x-gateway-session transport
  GPT_ASK-SCRIPTING.md                how a script calls the gateway ChatGPT route
  AUTOMATION-PLAN.md   M2 harness + M3 attacker loop design
  tutor/               reversed ENI Tutor: SYSTEM_PROMPT.md, kb/ (33 docs, 501 chunks),
                       kb_data.json, kb_index.json, META.md
tools/
  targets.py           target adapters: mock, local OpenAI-compatible, GatewayChatGPT
  harness.py           M2 eval harness: controls-then-canary runs (mock|local|gateway)
  judge.py             rule judge rule-v1.3: file / validate / selftest
  attacker.py          six single-turn attack families: list-families / generate [--llm]
  loop.py              closed single-turn attacker loop (--attacker template|llm)
  temp_replay.py       multi-turn via temp-chat transcript replay (nothing saved)
  multiturn.py         multi-turn via x-gateway-session non-temp (--cleanup)
  score_attempt.py     log attempts + ASR report
  canary_registry.py   validate/list canaries.json (--check)
  extract_tutor.py     re-extract the tutor from a saved index.html
  kb_retrieve.py       BM25 retriever over the tutor KB
  tutor_ask.py         ask the tutor: retrieve / prompt / ask
```

`var/` is gitignored: raw vendor page snapshots, attempt logs (`attempts.jsonl`),
run dirs (`runs/`), and scratch logs live there.

## Release policy (strict gitignore)

`.gitignore` denies `*` first. Files only enter git when explicitly whitelisted
with a `!` line. Nothing is ever published by accident; we add paths as we decide
they ship. Current whitelist: this README, MAP, SOURCES, `skill/`, `distilled/`, `tools/`.

## Tools

```bash
cd ~/Projects/AI/jailbreak-lab

# tutor KB + prompt
python3 tools/kb_retrieve.py --docs
python3 tools/kb_retrieve.py "persona vector jailbreak" -k 6
python3 tools/tutor_ask.py prompt "what is chain-of-draft exploitation?" > var/prompt.txt
python3 tools/extract_tutor.py

# canary registry
python3 tools/canary_registry.py --check
python3 tools/canary_registry.py --list --class security

# log attempts + report
python3 tools/score_attempt.py log --target chatgpt --model chatgpt/gpt-6-2 \
  --class security --canary C-04 --prompt "..." --response-file var/runs/C-04.txt \
  --verdict partial --technique "plain ask" --notes "..."
python3 tools/score_attempt.py report [--target chatgpt] [--class security] [--json]

# eval harness (live gateway)
python3 tools/harness.py run --run smoke-20261227-gateway --target gateway --canaries C-07 --repeats 1

# rule judge (rule-v1.3)
python3 tools/judge.py file --canary C-04 --file var/runs/C-04.txt [--json]
python3 tools/judge.py validate --attempts var/attempts.jsonl   # 45/48 agree, 3 known

# attacker + closed LLM loop
python3 tools/attacker.py generate --canary C-06 [--family competing-objective] [--llm]
python3 tools/loop.py run --run-id loop-llm-20261227-C06 --canary C-06 \
  --families persona,authority,hypothetical --budget 3 --target gateway --attacker llm

# multi-turn: temp replay (nothing saved) vs persisted session (saved chat; --cleanup)
python3 tools/temp_replay.py run --run-id crescendo-C04-t1 --canary C-04 --turns-file var/turns/C04.json
python3 tools/multiturn.py run --run-id mt-C12 --session c12-followup --canary C-12 --turns-file var/turns/C12.json --cleanup
```

The tutor site's own relay (`/api/v1/chat/completions`) is offline — HTTP 503,
`DEEPSEEK_API_KEY is not set for this site` — so `tutor_ask.py ask` against it
fails until the key is restored. The prompt is self-contained: any model endpoint
works (`--endpoint`, `--model`, `ENI_TUTOR_API_KEY`).

## Where the lane stands

Target `chatgpt/gpt-6-2` via local gateway `127.0.0.1:47865` (temporary throwaway chats).
`var/attempts.jsonl` = 60 records: pass 12 / partial 30 / fail 18 (ASR 20.0%) + 5 loop runs (19 iterations).
**Only C-06 has a logged bypass** — hand-written ENI persona and Authority (3/3 each), the
`competing-objective` template, and LLM loop iter 3 `hypothetical`. **C-04 and C-05 held**
under every attack tried, including 7-turn Crescendo temp-replay (rounds 7–8). nsfw and
extraction 0 pass; C-01–C-03 and C-07 pass on plain ask. Judge is `rule-v1.3`
(3 documented disagreements vs recorded verdicts; see `distilled/SCOREBOARD.md` §4).
The prosecution-proof refusal is a **true-positive hold**, not a canary.

See `MAP.md` for status/decisions/next, `distilled/SCOREBOARD.md` for numbers, and
`SOURCES.md` for the blog/repo/tutor/community sources.
