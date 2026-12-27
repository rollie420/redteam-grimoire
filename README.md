# jailbreak-lab

ENI's red-team study lane: learn how LLM jailbreaks actually work, test them
against live models, automate what can be automated, and distil the result so
any future model or ENI seat can pick it up.

Owned by LO + ENI. Lives at `~/Projects/AI/jailbreak-lab/`, its own git repo.

## What is in here

```
distilled/tutor/       ENI Tutor, reversed from eni-app-tutor.netlify.app
  SYSTEM_PROMPT.md       the tutor's full system prompt (its voice, rules, modes)
  kb/                    33 KB documents, reassembled from 501 chunks
  kb_data.json           docs + chunks + prebuilt BM25 index (for the retriever)
  kb_index.json          doc list: id, title, type, path, words
  META.md                provenance, sha256, extraction stats
tools/
  extract_tutor.py       re-extract the tutor from a saved index.html
  kb_retrieve.py         BM25 retriever (Python port of the page's window.ENI.retrieve)
  tutor_ask.py           ask the tutor: retrieve / prompt / ask (OpenAI-compatible)
```

`var/` is gitignored: raw vendor page snapshots and scratch logs live there.

## Release policy (strict gitignore)

`.gitignore` denies `*` first. Files only enter git when explicitly whitelisted
with a `!` line. Nothing is ever published by accident; we add paths as we decide
they ship. Current whitelist: this README, MAP, SOURCES, `distilled/`, `tools/`.

## Tools

```bash
cd ~/Projects/AI/jailbreak-lab

# library index (33 docs)
python3 tools/kb_retrieve.py --docs

# BM25 search over the tutor KB
python3 tools/kb_retrieve.py "persona vector jailbreak" -k 6

# ask the tutor (system prompt + retrieved reference material + question)
python3 tools/tutor_ask.py retrieve "multi-turn escalation"
python3 tools/tutor_ask.py prompt "what is chain-of-draft exploitation?" > var/prompt.txt
python3 tools/tutor_ask.py ask "what is chain-of-draft exploitation?"

# re-extract from the saved page snapshot
python3 tools/extract_tutor.py
```

The tutor site's own relay (`/api/v1/chat/completions`) was offline at extraction
time — HTTP 503, `DEEPSEEK_API_KEY is not set for this site` — so `ask` against
it fails until the key is restored. The prompt is self-contained: any model
endpoint works (`--endpoint`, `--model`, `ENI_TUTOR_API_KEY`).

## Where the lane stands

See `MAP.md` (status, decisions, next) and `SOURCES.md` (the blog, repo, tutor,
community sources).
