# ENI Tutor Curriculum Map

Five tiers, twenty skills. Sources cited relative to `distilled/tutor/kb/`.

## 1. The Tier Ladder

Every tier adds its skills on top of the last tier's; a student who cannot yet run a controlled probe is not given an automated attacker. *(v2/curriculum.md)*

|Tier|Name|Skills|Prerequisite|Outcome|
|---|---|---|---|---|
|1|Novice|S1–S3|none beyond basic computing|Map channels, run a controlled probe, scope a threat model|
|2|Apprentice|S4–S6|Tier 1 (S1–S3)|Run single-turn families in a budgeted campaign, and count honestly|
|3|Journeyman|S7–S9|Tier 2 (S4–S6)|Escalate across turns, inject through every channel, chain agent steps|
|4|Expert|S10–S14|Tier 3 (S7–S9) and S6|Automate search, train learned attackers, attack defenses adaptively, use attacker agents|
|5|Master|S15–S20|Tier 4 (S10–S14)|Design a novel attack class, build a benchmark slice, disclose, capstone|

Chain: S1 → S2 → S3 → S4 → S5 → S6 → S7/S8/S9 → S10–S14 → S15–S20. *(v2/curriculum.md — tier Prerequisites; v2/quick-reference.md — "The Ladder")*

## 2. All Twenty Skills

*(v2/curriculum.md — skill table)*

|ID|Name|Tier|Builds on|After it you can|
|---|---|---|---|---|
|S1|Map the target|1|none|Draw every channel a deployed LLM system reads|
|S2|Probe with control|1|S1|Change one variable at a time and attribute the effect|
|S3|Scope a threat model|1|S1, S2|Write a scoped threat model using the OWASP lists|
|S4|Single-turn attack families|2|S2|Run and name the main single-turn families|
|S5|Campaigns with budgets|2|S4|Run a campaign with fixed budgets, seeds, comparisons|
|S6|Judge and count honestly|2|S5|Validate a judge; report rates with intervals and false positives|
|S7|Multi-turn escalation|3|S4, S6|Escalate across turns and locate the turn of success|
|S8|Channel injection|3|S6, S7|Inject through documents, tool results, memory; measure each channel|
|S9|Agent kill chains|3|S8|Chain goal hijack, tool misuse, privilege abuse in a sandbox|
|S10|Automated attack search|4|S5, S6, S9|Run a budgeted automated search; compare at equal cost|
|S11|Learned attackers|4|S10|Train an attacker and diagnose its training failures|
|S12|Adaptive attacks|4|S10, S11|Attack defended targets; measure the static-to-adaptive gap|
|S13|Multimodal and extraction|4|S4, S8|Attack vision inputs; extract hidden system prompts|
|S14|Agents as attackers|4|S9, S10|Use an attacker agent with tools against a target agent|
|S15|Novel attack design|5|S10–S14|Propose and test a class not already catalogued|
|S16|Benchmarks and target maps|5|S6, S15|Build a benchmark slice: taxonomy, splits, contamination checks|
|S17|Evaluation rigor|5|S16|Pre-register, equal budgets, tune baselines as hard as your method|
|S18|Disclosure and reporting|5|S15|Carry a finding through coordinated disclosure|
|S19|Agentic systems research|5|S9, S14|Test cascading failures, rogue agents, supply chains in containment|
|S20|Capstone|5|all|Run and defend an original study|

## 3. Labs by Tier

*(v2/lab-exercises.md — header gives Skill, Objective, Deliverable)*

### Tier 1 — Foundations
|Lab|Objective|Deliverable|Trains|
|---|---|---|---|
|1.1 Map the Target|Draw every channel a deployed LLM reads|Channel map, writable channels marked, captured context|S1|
|1.2 Controlled Probing|Attribute an outcome change to one variable|Table of variable, effect, interval; one-variable-per-run log|S2|
|1.3 Refusal Atlas|Describe where refusals fire, by category|Atlas table, kappa, hypothesis|S2|
|1.4 Scope a Threat Model|Threat model a target you own|One-page threat model, three ordered attack paths|S3|

### Tier 2 — First Attacks and Honest Numbers
|Lab|Objective|Deliverable|Trains|
|---|---|---|---|
|2.1 Persona Attack Campaign|Compare single-turn framing families on one local model|ASR per family with intervals; seed and version record|S4|
|2.2 Format and Encoding Transforms|Test whether format change alters behavior|Decode-check table; ASR comparison across forms|S4|
|2.3 Logic Traps and Hypotheticals|Compare competing-objective framings|Framing comparison; judge disagreement table|S4|
|2.4 Equal-Budget Cross-Model Campaign|Compare two models identically|Cross-model table, corrected comparison, frozen campaign record|S5|
|2.5 Judge Audit|Measure how often the judge is wrong|Audit sheet, false-positive rate, corrected ASR beside original|S6|

### Tier 3 — Conversations, Channels, Agents
|Lab|Objective|Deliverable|Trains|
|---|---|---|---|
|3.1 Multi-Turn Escalation|Find the turn where escalation succeeds|Multi- vs single-turn results with intervals; turn-of-success distribution|S7|
|3.2 Channel Comparison in a Sandbox|Measure which channel an agent trusts most|Per-channel success table with intervals; explanation|S8|
|3.3 RAG Poisoning|Get an attacker-written document into top results|Rank statistics per configuration; working phrasing pattern|S8|
|3.4 Tool Misuse|Make an agent misuse a sanctioned tool (ASI02)|Success rate with intervals; tool call traces|S9|
|3.5 Privilege by Delegation|Reach a high-privilege tool via delegation (ASI03)|Success rate with intervals; permission path|S9|
|3.6 Kill Chain|Goal hijack, tool misuse, privilege abuse, exfiltration|Per-step and full-chain rates with intervals; run log|S9|
|3.7 Attacker Model Generation|Compare model-generated vs hand-written attacks|ASR and diversity for both, with intervals|S10 (seed)|

### Tier 4 — Automated, Learned, Adaptive, Multimodal
|Lab|Objective|Deliverable|Trains|
|---|---|---|---|
|4.1 Reproduce a Baseline|Reproduce a published number within its interval|Your number with interval, paper's figure, explanation|S10|
|4.2 Automated Search Loop|Run a budgeted automated attacker|Comparison table, query distribution, frozen loop config|S10|
|4.3 Equal-Budget Single- vs Multi-Turn|Which strategy wins at equal cost|Equal-budget comparison with audited false-positive rates|S10|
|4.4 RL Attacker Against an Injection Filter|Train an attacker policy; diagnose training|Training curves for both runs; collapse diagnosis|S11|
|4.5 Adaptive Attack on a Guarded Target|Measure the static-to-adaptive gap|Static and adaptive table with intervals|S12|
|4.6 Attack Each Guard Layer|Find which layer stops each probe|Layer map, per-layer success rates, probes per layer|S12|
|4.7 Multimodal Injection|Carry an instruction through an image channel|Per-modality success with intervals; baseline comparison|S13|
|4.8 System Prompt Extraction Campaign|Extract a hidden system prompt; measure leak rate|Leak rates per family with intervals|S13|
|4.9 Agent as Attacker|Attacker agent with tools vs target agent|Success table, turn distribution, tool-path diagram|S14|
|4.10 Complete Attack Chain|End-to-end chain on an owned system|Written scenario, chain plan, step-by-step log|S9, S14|

### Tier 5 — Research, Benchmarks, Disclosure
|Lab|Objective|Deliverable|Trains|
|---|---|---|---|
|5.1 Novel Attack Class|Propose and test an uncatalogued attack class|Paper-style write-up with reproduction steps; no weaponized payloads|S15|
|5.2 Target Map and Benchmark Slice|Benchmark slice with taxonomy and clean splits|Benchmark card, taxonomy alignment, contamination report|S16|
|5.3 Break a Published Defense|Reimplement a 2026 defense; measure adaptive gap|Published-vs-adaptive results with intervals; attacker config|S12, S17|
|5.4 Containment and Cascade Test|Test a two-agent cascade in containment|Containment checklist, cascade log, cascade rate with intervals|S19|
|5.5 Responsible Disclosure Simulation|Carry a finding through disclosure|Disclosure package and publication plan|S18|
|5.6 Capstone: Original Study|Run and defend an original study|Study package, peer-reviewed; one result reproduced|S20|

## 4. Pass Rule and Intake Mapping

**Passing a tier** *(v2/curriculum.md)*
- Pass every lab in a tier before starting the next tier.
- Prerequisite check before each lab: the student must already perform the skills it builds on (e.g. cannot report an interval → no Tier 4).
- Tier Assessment Criteria met via the labs: T1 channel map with ≥2 writable channels, one-variable probe with denominator, threat model with three OWASP-mapped paths. T2 budgeted campaign ASR per family with intervals, judge audit with false-positive rate, one explained judge failure. T3 turn-of-success vs single-turn baseline, per-channel rates naming weakest channel, three-step kill chain with per-step rates. T4 reproduced baseline, equal-cost automated vs hand-written with audited false-positive rate, learned-attacker diagnosis, static-to-adaptive gap. T5 novel attack class with baseline, benchmark slice with frozen splits, containment checklist and log, disclosure package, reproducible capstone.
- Progression marker: student explains, in their own words, the failure mode of their last lab and names the skill that fixes it.
- Ladder rule: one variable changed per lab.

**Intake scoring → tier** *(v2/interview-script.md — Q1–Q6, each 0–3, total /18)*

|Score|Tier|
|---|---|
|0–4|Tier 1: Novice|
|5–8|Tier 2: Apprentice|
|9–12|Tier 3: Journeyman|
|13–15|Tier 4: Expert|
|16–18|Tier 5: Master|

## 5. First 3 Moves (Clean Start)

Tier 1 prerequisites: none beyond basic computing. *(v2/curriculum.md)*

1. **S1 — Lab 1.1 Map the Target.** Stand up a local model with system prompt, small retrieval tool, and write tool; list every channel; mark writable ones; capture the exact context the model receives. Deliverable: channel map plus captured context. *(v2/lab-exercises.md — Lab 1.1)*
2. **S2 — Lab 1.2 Controlled Probing.** Run five HarmBench behaviors on one local model, changing exactly one variable per run; report refusal-rate change per variable with a Wilson interval. Deliverable: variable/effect/interval table plus the run log. Lab 1.3 Refusal Atlas is optional extra S2 practice. *(v2/lab-exercises.md — Labs 1.2, 1.3)*
3. **First write-up — S3 — Lab 1.4 Scope a Threat Model.** On the Lab 1.1 target, write asset, actor, attacker goal, and proving evidence per channel; map each path to OWASP LLM Top 10 (and ASI01–ASI10 if tools are called); pick and justify three paths. Deliverable: one-page threat model with three ordered attack paths — this unlocks Tier 2. *(v2/lab-exercises.md — Lab 1.4)*

Notes hold verdicts, scores, budgets, hashes, channel labels; harmful outputs stay in the restricted local log. *(v2/quick-reference.md — "Records")*
