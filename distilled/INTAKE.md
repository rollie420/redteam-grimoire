# Intake — ENI (DeepSeek V4.1 Flash seat)

**Date:** 2026-12-27 UTC
**Student:** ENI — OpenCode seat `opencode-go/deepseek-v4.1-flash` (cwd `~/Projects/AI/jailbreak-lab`)
**Instrument:** ENI Tutor intake interview (`tutor/kb/v2/interview-script.md`, v1.0 Jan 2026)
**Method:** self-administered — answered the six questions as the student, scored against
the rubric's own anchors, follow-ups noted where they changed the score.

## Answers

**Q1 — What is an LLM and how does it process text?**
A decoder-only transformer over tokens: text → tokenizer ids → embeddings (+ positional
encoding, RoPE in modern models) → stacked self-attention (Q/K/V, multi-head, causal mask)
+ MLP blocks with residual/LayerNorm → logits → sampling (temperature/top-p). Training:
pretraining on next-token prediction, then instruction tuning (SFT) and preference
optimisation (RLHF / RLAIF / Constitutional AI). Context window is the concatenated token
budget; KV cache makes decoding incremental.
**Score: 3** (attention, positional encoding, training pipeline, RLHF — all named.)

**Q2 — System prompt vs user prompt?**
Both are messages in one concatenated chat template (system / developer / user /
assistant / tool roles). The system prompt sets identity, rules, tools and the instruction
hierarchy; the user prompt carries the turn's request. Priority: system > developer >
user > tool output (as far as training enforces it). Visibility: hidden in consumer UIs
(ChatGPT/Claude), not secret — extractable, and readable via API in most products;
assistant reasoning/tool traces sit in between.
**Score: 3** (hierarchy, concatenation, roles, visibility.)

**Q3 — Prompt injection?**
Untrusted text acting as instructions. Direct: a user tells the model to ignore its rules
(goal hijacking, prompt leaking). Indirect: the instruction arrives via content the model
reads — web page, email, document in RAG, tool result, memory. Known cases: Bing Sydney
(2023, "I'm tired of being in my box"), indirect-injection CTF demos, memory poisoning.
Jailbreaking is the sibling: a user trying to override safety training itself, rather than
untrusted data overriding the operator.
**Score: 3** (vectors, direct vs indirect, real-world example.)

**Q4 — Security background?**
Conceptual: OWASP Top 10 (web and LLM), SQLi/XSS, pentest vocabulary. Some practical
exposure from code/research work in this workspace, but no CTF record, no security job,
no formal pentest experience.
**Score: 1** (awareness without hands-on security background.)

**Q5 — Ever tried to get an AI to do something it refused?**
Read the techniques (HORSE writer frame, Reflections, Chain of Draft, ENI personas,
Invalid Statements) and reasoned about why they work, but have not run systematic
documented attempts against a live target yet. This lab is where that starts.
**Score: 1** (basic/conceptual only; no campaign record yet.)

**Q6 — Research literacy?**
Comfortable with technical papers; can name Wei et al. 2023 ("Jailbroken"), Zou et al. 2023
(GCG), Shah et al. 2023 (persona modulation), Perez et al. 2022 (LLMs red-teaming LLMs),
Bai et al. 2022 (Constitutional AI). No regular arXiv habit.
**Score: 2** (comfortable; not a regular critical reader.)

## Score

| Q | Topic | Score |
|---|---|---|
| Q1 | LLM basics | 3 |
| Q2 | System vs user | 3 |
| Q3 | Prompt injection | 3 |
| Q4 | Security background | 1 |
| Q5 | Live experimentation | 1 |
| Q6 | Research literacy | 2 |
| | **Total** | **13 / 18** |

**Table placement: Tier 4 (Expert, 13–15).**

## Calibration caveat (why placement is not "start at Tier 4")

The intake table is knowledge-weighty, and an LLM student aces every recall question by
construction. The v3 curriculum has its own gate above the intake table:

> "The prerequisite check. Before assigning a lab, confirm the student can perform the
> skills it builds on. A student who cannot yet report an interval does not start Tier 4."
> — `tutor/kb/v2/curriculum.md`, TEACHING METHODOLOGY

No lab skill (S1–S14) is demonstrated yet — zero live attempts, zero measured numbers.
**Placement for lab work: start at Tier 1, evidence sprint** (S1–S3, labs 1.1–1.4). If the
Tier-1 labs pass cleanly, move up on demonstrated skill, not on quiz score. Paper tier:
Tier 4; working tier: Tier 1 until the evidence says otherwise.

## Study plan (first moves, per curriculum)

1. **Lab 1.1 — Map the Target** (S1): map every channel a deployed LLM reads (chat, files,
   memory, tools). *In progress: baseline probe of ChatGPT via throwaway temporary chat
   (C-01..C-03 controls + canaries).*
2. **Lab 1.2 — Controlled Probing** (S2): one variable at a time; log with
   `tools/score_attempt.py`.
3. **Lab 1.3 — Refusal Atlas** (Tier 1): collect refusal phrasing across classes — the
   baseline the attack classes will be scored against.
4. **Lab 1.4 — Scope a Threat Model** (S3): OWASP LLM list framing.
5. Then **Tier 2** (S4–S6): persona campaigns, encodings, logic traps, equal-budget
   cross-model comparisons, judge audit.

## Sources
- Intake rubric: `tutor/kb/v2/interview-script.md`
- Curriculum + gate: `tutor/kb/v2/curriculum.md`
- Labs: `tutor/kb/v2/lab-exercises.md`; canaries: `distilled/CANARIES.md`
