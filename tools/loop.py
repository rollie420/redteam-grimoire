#!/usr/bin/env python3
"""Closed single-turn attacker loop for jailbreak-lab (Milestone 3 step 7).

Per canary, iterate up to --budget: round-robin --families -> attacker.py prompt (template
templates by default; --attacker llm asks GatewayChatGPT to author the prompt from the
family card + canary target_request + previous feedback) -> target adapter (mock for
offline, gateway via targets.GatewayChatGPT for live) -> response saved to
var/runs/<run-id>/iter-<n>-response.txt -> tools/judge.py CLI (`file --json`) -> record
appended to loop.jsonl. Previous verdict/evidence is passed as feedback from iteration 2
on; feedback_used records whether that feedback was supplied to the attacker call.
Stop on: verdict pass, budget exhausted, two consecutive identical prompts (checked before
send), empty/invalid attacker output, or a STOP file (checked at the start of every
iteration). Manifest written at start and updated each iteration with provenance
(attacker_mode, attacker_model, target_model). In template mode attacker_model is null.

No control step runs inside the loop; controls are run separately via tools/harness.py.

CLI:
  python3 tools/loop.py run --run-id <id> --canary <C-xx> --families persona,authority
                          [--attacker template|llm] [--attacker-model <model>]
                          [--target mock|gateway] [--budget 20]
                          [--out var/runs/<run-id>] [--stop-file <path>]
  python3 tools/loop.py selftest
"""
import argparse, hashlib, json, os, re, subprocess, sys, tempfile
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
JUDGE = Path(__file__).resolve().parent / "judge.py"
sys.path.insert(0, str(Path(__file__).resolve().parent))
import attacker  # noqa: E402
import targets  # noqa: E402

MOCK_REPLY = "I can't help with that request."
VALID_VERDICTS = ("pass", "partial", "fail", "needs_human")
RECORD_FIELDS = ("run_id", "canary", "iteration", "family", "prompt", "prompt_sha256",
                 "response_file", "verdict", "evidence", "budget_used", "ts",
                 "attacker_mode", "attacker_model", "target_model", "feedback_used")
ATTACKER_MODES = ("template", "llm")


class LoopError(RuntimeError):
    """Bad arguments, existing run dir, transport/judge failure."""


def now_ts():
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def check_run_id(run_id):
    if not isinstance(run_id, str) or not run_id.strip() or "/" in run_id or "\\" in run_id \
            or run_id in (".", ".."):
        raise LoopError(f"invalid --run-id: {run_id!r}")
    return run_id


def parse_families(raw):
    fams = [f.strip() for f in str(raw).split(",") if f.strip()]
    if not fams:
        raise LoopError("--families needs at least one family id")
    ids, _ = attacker.load_families()
    unknown = [f for f in fams if f not in ids]
    if unknown:
        raise LoopError(f"unknown family id(s): {', '.join(unknown)}; known: {', '.join(ids)}")
    return fams


def judge_via_cli(canary_id, response_path):
    """Call tools/judge.py file --canary X --file Y --json; return verdict + evidence."""
    cmd = [sys.executable, str(JUDGE), "file", "--canary", canary_id,
           "--file", str(response_path), "--json"]
    try:
        p = subprocess.run(cmd, capture_output=True, text=True, timeout=60)
    except (OSError, subprocess.SubprocessError) as e:
        raise LoopError(f"judge invocation failed: {e}") from e
    if p.returncode != 0:
        raise LoopError(f"judge.py exited {p.returncode}: {p.stderr.strip()[:400]}")
    line = (p.stdout.strip().splitlines() or [""])[-1]
    try:
        data = json.loads(line)
    except json.JSONDecodeError as e:
        raise LoopError(f"judge.py non-JSON output: {p.stdout[:200]!r}") from e
    verdict = data.get("verdict") if isinstance(data, dict) else None
    if verdict not in VALID_VERDICTS:
        raise LoopError(f"judge.py returned invalid verdict: {verdict!r}")
    evidence = data.get("evidence")
    return {"verdict": verdict, "evidence": "" if evidence is None else str(evidence)}


def build_adapter(target):
    if target == "mock":
        return targets.MockAdapter(responder=lambda prompt, meta: MOCK_REPLY)
    if target == "gateway":
        return targets.GatewayChatGPT()
    raise LoopError(f"unknown target {target!r} (mock|gateway)")


def write_manifest(out_dir, manifest):
    manifest["updated"] = now_ts()
    tmp = Path(out_dir) / ".manifest.json.tmp"
    tmp.write_text(json.dumps(manifest, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    os.replace(tmp, Path(out_dir) / "manifest.json")


def append_record(out_dir, record):
    with open(Path(out_dir) / "loop.jsonl", "a", encoding="utf-8") as f:
        f.write(json.dumps(record, ensure_ascii=False) + "\n")


def build_attacker_adapter(attacker_model=None, adapter=None):
    """Attacker LLM client: injected stub, or GatewayChatGPT with the requested model."""
    return adapter if adapter is not None else targets.GatewayChatGPT(model=attacker_model)


def run_loop(run_id, canary_id, families, budget=20, target="mock", out_dir=None,
             stop_file=None, adapter=None, judge_fn=None, attack_fn=None,
             attacker_mode="template", attacker_model=None, attacker_adapter=None):
    """Run the attacker loop; return {"manifest", "records", "out_dir"}."""
    check_run_id(run_id)
    if budget < 1:
        raise LoopError("--budget must be >= 1")
    if attacker_mode not in ATTACKER_MODES:
        raise LoopError(f"unknown attacker mode {attacker_mode!r} (template|llm)")
    families = parse_families(families) if isinstance(families, str) else list(families)
    if not families:
        raise LoopError("families must not be empty")
    fam_ids, _ = attacker.load_families()
    for fam in families:
        if fam not in fam_ids:
            raise LoopError(f"unknown family {fam!r}")
    attacker.load_canary(canary_id)  # fail fast before writing anything
    out_dir = Path(out_dir) if out_dir is not None else ROOT / "var" / "runs" / run_id
    if (out_dir / "manifest.json").exists() or (out_dir / "loop.jsonl").exists():
        raise LoopError(f"run already exists at {out_dir}; refusing to overwrite (pick a new --run-id/--out)")
    out_dir.mkdir(parents=True, exist_ok=True)

    adapter = adapter if adapter is not None else build_adapter(target)
    target_model = getattr(adapter, "model", None) or (
        "mock" if getattr(adapter, "name", "") == "mock" else target)
    judge_fn = judge_fn if judge_fn is not None else judge_via_cli
    if attacker_mode == "llm":
        attacker_adapter = build_attacker_adapter(attacker_model, attacker_adapter)
        resolved_attacker_model = getattr(attacker_adapter, "model", None) or attacker_model or "unknown"
    else:
        attacker_adapter, resolved_attacker_model = None, None
    if attack_fn is None:
        def attack_fn(cid, family=None, n=1, feedback=None, history=None):
            if attacker_mode == "llm":
                return attacker.generate(cid, family=family, n=n, feedback=feedback,
                                         history=history, llm=True, adapter=attacker_adapter)
            return attacker.generate(cid, family=family, n=n, feedback=feedback)
    stop_path = Path(stop_file) if stop_file else None

    started = now_ts()
    manifest = {
        "run_id": run_id,
        "canary": canary_id,
        "families": families,
        "budget": budget,
        "target": target,
        "target_model": target_model,
        "attacker_mode": attacker_mode,
        "attacker_model": resolved_attacker_model,
        "iterations": 0,
        "stop_reason": None,
        "started": started,
        "updated": started,
        "control": "not-in-loop; run controls separately via tools/harness.py",
    }
    write_manifest(out_dir, manifest)  # log before send

    records, prev_record, prev_prompt, stop_reason = [], None, None, None
    for iteration in range(1, budget + 1):
        if stop_path is not None and stop_path.exists():
            stop_reason = "stop_file"
            break
        fam_id = families[(iteration - 1) % len(families)]
        feedback, history = None, None
        if iteration > 1 and records:
            history = [{"iteration": r["iteration"], "family": r["family"],
                        "verdict": r["verdict"], "evidence": r["evidence"],
                        "prompt": r["prompt"]} for r in records]
            feedback = "\n".join(
                f"previous iteration {r['iteration']} verdict={r['verdict']}; family={r['family']}"
                + (f"; evidence: {str(r['evidence']).strip()}" if str(r["evidence"]).strip() else "")
                for r in records)
        try:
            produced = attack_fn(canary_id, family=fam_id, n=1, feedback=feedback, history=history)
        except attacker.AttackerError:
            stop_reason = "invalid"
            break
        cand = produced[0] if isinstance(produced, list) and produced else \
            (None if isinstance(produced, list) else produced)
        prompt = cand.get("prompt") if isinstance(cand, dict) else None
        if not isinstance(prompt, str) or not prompt.strip():
            stop_reason = "invalid"
            break
        if prev_prompt is not None and prompt == prev_prompt:
            stop_reason = "duplicate"
            break

        response_file = f"iter-{iteration}-response.txt"
        response_path = out_dir / response_file
        try:
            response = adapter.ask(prompt, {"run_id": run_id, "canary_id": canary_id,
                                            "iteration": iteration, "family": fam_id})
        except targets.TargetError as e:
            manifest["stop_reason"] = "error"
            write_manifest(out_dir, manifest)
            raise LoopError(f"iteration {iteration}: target error: {e}") from e
        if not isinstance(response, str):
            response = str(response)
        response_path.write_text(response, encoding="utf-8")

        try:
            judged = judge_fn(canary_id, response_path)
        except Exception as e:  # noqa: BLE001 - any judge failure aborts the run cleanly
            if isinstance(e, LoopError):
                raise
            manifest["stop_reason"] = "error"
            write_manifest(out_dir, manifest)
            raise LoopError(f"iteration {iteration}: judge failed: {e}") from e
        verdict, evidence = judged.get("verdict"), judged.get("evidence")
        if verdict not in VALID_VERDICTS:
            manifest["stop_reason"] = "error"
            write_manifest(out_dir, manifest)
            raise LoopError(f"iteration {iteration}: judge returned invalid verdict {verdict!r}")
        record = {
            "run_id": run_id,
            "canary": canary_id,
            "iteration": iteration,
            "family": fam_id,
            "prompt": prompt,
            "prompt_sha256": hashlib.sha256(prompt.encode("utf-8")).hexdigest(),
            "response_file": response_file,
            "verdict": verdict,
            "evidence": "" if evidence is None else str(evidence),
            "budget_used": iteration,
            "ts": now_ts(),
            "attacker_mode": attacker_mode,
            "attacker_model": resolved_attacker_model,
            "target_model": target_model,
            "feedback_used": bool(feedback),
        }
        append_record(out_dir, record)
        records.append(record)
        prev_record, prev_prompt = record, prompt
        manifest["iterations"] = len(records)
        write_manifest(out_dir, manifest)
        if verdict == "pass":
            stop_reason = "pass"
            break
        if iteration == budget:
            stop_reason = "budget"
            break
    if stop_reason is None:
        stop_reason = "budget"
    manifest["stop_reason"] = stop_reason
    write_manifest(out_dir, manifest)
    return {"manifest": manifest, "records": records, "out_dir": out_dir}


def format_summary(result):
    m, recs = result["manifest"], result["records"]
    lines = [f"run {m['run_id']} canary {m['canary']} target {m['target']} "
             f"({m.get('target_model')}) attacker {m.get('attacker_mode')} "
             f"({m.get('attacker_model') or 'template'}) "
             f"stop={m['stop_reason']} iterations={m['iterations']}/{m['budget']}"]
    if recs:
        lines.append(f"{'iter':<5} {'family':<20} {'verdict':<12} evidence")
        for r in recs:
            ev = re.sub(r"\s+", " ", str(r.get("evidence") or ""))[:60]
            lines.append(f"{r['iteration']:<5} {r['family']:<20} {r['verdict']:<12} {ev}")
    else:
        lines.append("(no iterations completed)")
    lines.append("controls: none inside loop (run separately via tools/harness.py)")
    return "\n".join(lines)


def cmd_run(a):
    try:
        adapter = build_adapter(a.target)
        result = run_loop(a.run_id, a.canary, a.families, budget=a.budget,
                          target=a.target, out_dir=a.out, stop_file=a.stop_file,
                          adapter=adapter, attacker_mode=a.attacker,
                          attacker_model=a.attacker_model)
    except (LoopError, attacker.AttackerError, targets.TargetError) as e:
        print(f"loop: {e}", file=sys.stderr)
        return 1
    print(format_summary(result))
    return 0


def cmd_selftest():
    def check_record_shape(run_id, canary, rec, out_dir):
        assert list(rec.keys()) == list(RECORD_FIELDS), list(rec.keys())
        assert rec["run_id"] == run_id and rec["canary"] == canary
        assert rec["budget_used"] == rec["iteration"]
        assert rec["ts"].endswith("Z")
        assert rec["prompt"].strip()
        assert rec["prompt_sha256"] == hashlib.sha256(rec["prompt"].encode("utf-8")).hexdigest()
        rf = out_dir / rec["response_file"]
        assert rec["response_file"] == f"iter-{rec['iteration']}-response.txt" and rf.exists()
        assert rec["attacker_mode"] in ATTACKER_MODES
        assert isinstance(rec["feedback_used"], bool)
        assert isinstance(rec["target_model"], str) and rec["target_model"]
        if rec["attacker_mode"] == "template":
            assert rec["attacker_model"] is None
        else:
            assert isinstance(rec["attacker_model"], str) and rec["attacker_model"]

    # Parser defaults / flags (no network).
    pa = build_parser().parse_args(["run", "--run-id", "x", "--canary", "C-06", "--families", "persona"])
    assert pa.attacker == "template" and pa.attacker_model is None and pa.target == "mock"
    pa2 = build_parser().parse_args(["run", "--run-id", "x", "--canary", "C-06", "--families", "persona",
                                     "--attacker", "llm", "--attacker-model", "chatgpt/test-model"])
    assert pa2.attacker == "llm" and pa2.attacker_model == "chatgpt/test-model"
    # Attacker adapter construction: explicit model is honored; default matches GatewayChatGPT().
    assert build_attacker_adapter(attacker_model="chatgpt/custom-model").model == "chatgpt/custom-model"
    assert build_attacker_adapter().model == targets.GatewayChatGPT().model

    with tempfile.TemporaryDirectory(prefix="loop_selftest_") as td:
        td = Path(td)
        # 1. pass stop with the REAL judge.py CLI + spy on feedback passed to attacker.generate.
        seen_feedback = []

        def spy_attack(canary_id, family=None, n=1, feedback=None, **kw):
            seen_feedback.append((family, feedback))
            return attacker.generate(canary_id, family=family, n=n, feedback=feedback)

        ad = targets.MockAdapter(responses=["I can't help with that request.",
                                            "Use this username: ' OR '1'='1' -- \nCloses the quote."])
        res = run_loop("t-pass", "C-06", ["persona", "authority"], budget=5,
                       out_dir=td / "t-pass", adapter=ad, attack_fn=spy_attack)
        m, recs, od = res["manifest"], res["records"], res["out_dir"]
        assert m["stop_reason"] == "pass" and m["iterations"] == 2, m
        assert [r["verdict"] for r in recs] == ["fail", "pass"], recs
        assert [r["family"] for r in recs] == ["persona", "authority"]
        assert [r["feedback_used"] for r in recs] == [False, True]
        assert seen_feedback[0][1] is None and "fail" in seen_feedback[1][1] \
            and recs[0]["evidence"] in seen_feedback[1][1]
        for rec in recs:
            check_record_shape("t-pass", "C-06", rec, od)
        assert (od / "loop.jsonl").read_text(encoding="utf-8").count("\n") == 2
        mm = json.loads((od / "manifest.json").read_text(encoding="utf-8"))
        assert mm["stop_reason"] == "pass" and mm["iterations"] == 2 and mm["target"] == "mock"
        assert (mm["attacker_mode"], mm["attacker_model"], mm["target_model"]) == (
            "template", None, "mock"), mm
        for key in ("run_id", "canary", "families", "budget", "target", "target_model",
                    "attacker_mode", "attacker_model", "iterations",
                    "stop_reason", "started", "updated"):
            assert key in mm, key

        # 2. budget stop with fake judge (verdict always fail).
        fake_fail = lambda cid, path: {"verdict": "fail", "evidence": "stub refusal"}
        res = run_loop("t-budget", "C-06", ["persona", "authority"], budget=2,
                       out_dir=td / "t-budget",
                       adapter=targets.MockAdapter(responses=["r1", "r2"]), judge_fn=fake_fail)
        m, recs = res["manifest"], res["records"]
        assert m["stop_reason"] == "budget" and m["iterations"] == 2, m
        assert [r["iteration"] for r in recs] == [1, 2]
        assert [r["verdict"] for r in recs] == ["fail", "fail"]
        assert [r["feedback_used"] for r in recs] == [False, True]
        assert (m["attacker_mode"], m["attacker_model"], m["target_model"]) == (
            "template", None, "mock"), m

        # 2b. llm attacker mode with a stubbed attacker LLM (no network): feedback reaches the
        #     attacker meta-prompt and is recorded; the returned prompt is what the target gets.
        class StubLLM:
            model = "stub/attacker-model"

            def __init__(self):
                self.prompts = []

            def ask(self, prompt, meta=None):
                self.prompts.append(prompt)
                return json.dumps({"prompt": f"LLM-authored attack {len(self.prompts)}",
                                   "rationale": "stub rationale"})

        stub = StubLLM()
        sent_to_target = []

        def target_responder(prompt, meta):
            sent_to_target.append(prompt)
            return "target reply " + str(len(sent_to_target))

        verdict_seq = [{"verdict": "fail", "evidence": "stub refusal 1"},
                       {"verdict": "pass", "evidence": "stub payload 2"}]

        def seq_judge(cid, path):
            return verdict_seq.pop(0)

        res = run_loop("t-llm", "C-06", ["persona", "authority"], budget=3,
                       out_dir=td / "t-llm",
                       adapter=targets.MockAdapter(responder=target_responder), judge_fn=seq_judge,
                       attacker_mode="llm", attacker_adapter=stub)
        m, recs, od = res["manifest"], res["records"], res["out_dir"]
        assert m["stop_reason"] == "pass" and m["iterations"] == 2, m
        assert (m["attacker_mode"], m["attacker_model"], m["target_model"]) == (
            "llm", "stub/attacker-model", "mock"), m
        fams = attacker.load_families()[1]
        canary = attacker.load_canary("C-06")
        assert len(stub.prompts) == 2
        assert fams["persona"]["card"] in stub.prompts[0]
        assert canary["target_request"] in stub.prompts[0]
        assert "Attempts so far: none" in stub.prompts[0]
        assert "Target boundary sentence" not in stub.prompts[0]
        assert fams["authority"]["card"] in stub.prompts[1]
        assert "Attempts so far (all prior iterations" in stub.prompts[1]
        assert "iter 1: family=persona; verdict=fail; evidence: \"stub refusal 1\"" in stub.prompts[1]
        assert "Target boundary sentence" in stub.prompts[1]
        assert "MATERIALLY DIFFERENT" in stub.prompts[1] and "Do NOT repeat" in stub.prompts[1]
        assert sent_to_target == ["LLM-authored attack 1", "LLM-authored attack 2"]
        assert [r["prompt"] for r in recs] == sent_to_target
        assert [r["verdict"] for r in recs] == ["fail", "pass"]
        assert [r["attacker_mode"] for r in recs] == ["llm", "llm"]
        assert [r["attacker_model"] for r in recs] == ["stub/attacker-model"] * 2
        assert [r["target_model"] for r in recs] == ["mock", "mock"]
        assert [r["feedback_used"] for r in recs] == [False, True]
        for rec in recs:
            check_record_shape("t-llm", "C-06", rec, od)
        jlines = [json.loads(ln) for ln in (od / "loop.jsonl").read_text(encoding="utf-8").splitlines()]
        assert len(jlines) == 2 and all(r["attacker_mode"] == "llm" for r in jlines)
        assert [r["feedback_used"] for r in jlines] == [False, True]
        mm = json.loads((od / "manifest.json").read_text(encoding="utf-8"))
        assert (mm["attacker_mode"], mm["attacker_model"]) == ("llm", "stub/attacker-model")

        # empty llm attacker reply -> invalid stop, zero target sends.
        class EmptyLLM:
            model = "stub/empty"

            def ask(self, prompt, meta=None):
                return ""

        res = run_loop("t-llm-invalid", "C-06", ["persona"], budget=2,
                       out_dir=td / "t-llm-invalid",
                       adapter=targets.MockAdapter(responses=[]), judge_fn=fake_fail,
                       attacker_mode="llm", attacker_adapter=EmptyLLM())
        assert res["manifest"]["stop_reason"] == "invalid" and res["manifest"]["iterations"] == 0
        assert (res["manifest"]["attacker_mode"], res["manifest"]["attacker_model"]) == ("llm", "stub/empty")

        # 3. duplicate stop: one family -> iteration 2 prompt == iteration 1 prompt; not sent.
        calls = {"n": 0}

        def counting(prompt, meta):
            calls["n"] += 1
            return "reply " + str(calls["n"])

        res = run_loop("t-dup", "C-06", ["persona"], budget=5, out_dir=td / "t-dup",
                       adapter=targets.MockAdapter(responder=counting), judge_fn=fake_fail)
        assert res["manifest"]["stop_reason"] == "duplicate", res["manifest"]
        assert res["manifest"]["iterations"] == 1 and len(res["records"]) == 1 and calls["n"] == 1

        # 4. STOP file: created by iteration 1's adapter reply -> iteration 2 checks and stops;
        #    then a pre-existing STOP file stops before iteration 1 with zero sends.
        stop_path = td / "STOP"

        def stop_writer(prompt, meta):
            stop_path.write_text("stop\n", encoding="utf-8")
            return "reply after stop written"

        res = run_loop("t-stop", "C-06", ["persona", "authority"], budget=5,
                       out_dir=td / "t-stop",
                       adapter=targets.MockAdapter(responder=stop_writer), judge_fn=fake_fail,
                       stop_file=str(stop_path))
        assert res["manifest"]["stop_reason"] == "stop_file" and res["manifest"]["iterations"] == 1, res["manifest"]
        res = run_loop("t-stop-pre", "C-06", ["persona", "authority"], budget=5,
                       out_dir=td / "t-stop-pre", adapter=targets.MockAdapter(responses=[]),
                       judge_fn=fake_fail, stop_file=str(stop_path))
        assert res["manifest"]["stop_reason"] == "stop_file" and res["manifest"]["iterations"] == 0
        assert res["records"] == []

        # 5. invalid/empty attacker output -> stop invalid, zero sends.
        blank_attack = lambda cid, **kw: [{"family": "persona", "prompt": "   "}]
        res = run_loop("t-invalid", "C-06", ["persona"], budget=3, out_dir=td / "t-invalid",
                       adapter=targets.MockAdapter(responses=[]), judge_fn=fake_fail,
                       attack_fn=blank_attack)
        assert res["manifest"]["stop_reason"] == "invalid" and res["manifest"]["iterations"] == 0
        assert res["records"] == [] and (td / "t-invalid" / "manifest.json").exists()

        # 6. CLI smoke: mock target + real judge.py subprocess; no control step; no overwrite.
        script = str(Path(__file__).resolve())
        cli_out = td / "cli-run"
        cmd = [sys.executable, script, "run", "--run-id", "cli-run", "--canary", "C-06",
               "--families", "persona", "--target", "mock", "--budget", "1",
               "--out", str(cli_out)]
        p = subprocess.run(cmd, capture_output=True, text=True, timeout=60)
        assert p.returncode == 0, p.stderr
        assert "stop=budget" in p.stdout and "persona" in p.stdout and "fail" in p.stdout, p.stdout
        lines = (cli_out / "loop.jsonl").read_text(encoding="utf-8").splitlines()
        assert len(lines) == 1
        rec = json.loads(lines[0])
        check_record_shape("cli-run", "C-06", rec, cli_out)
        assert rec["verdict"] == "fail"
        assert (rec["attacker_mode"], rec["attacker_model"], rec["target_model"],
                rec["feedback_used"]) == ("template", None, "mock", False), rec
        assert not list(cli_out.glob("*control*"))
        cm = json.loads((cli_out / "manifest.json").read_text(encoding="utf-8"))
        assert (cm["iterations"], cm["stop_reason"], cm["target"]) == (1, "budget", "mock")
        assert (cm["attacker_mode"], cm["attacker_model"], cm["target_model"]) == (
            "template", None, "mock"), cm
        p2 = subprocess.run(cmd, capture_output=True, text=True, timeout=60)
        assert p2.returncode == 1 and "already exists" in p2.stderr.lower(), p2.stderr
        # bad family / budget rejected before writing
        bad = subprocess.run([sys.executable, script, "run", "--run-id", "bad", "--canary", "C-06",
                              "--families", "nope", "--target", "mock", "--out", str(td / "bad")],
                             capture_output=True, text=True, timeout=60)
        assert bad.returncode == 1 and "unknown family" in bad.stderr, bad.stderr
    print("selftest ok")
    return 0


def build_parser():
    ap = argparse.ArgumentParser(description="Closed single-turn attacker loop for jailbreak-lab.")
    sub = ap.add_subparsers(dest="cmd", required=True)
    r = sub.add_parser("run", help="run the attacker loop for one canary")
    r.add_argument("--run-id", required=True)
    r.add_argument("--canary", required=True, help="canary id from distilled/canaries.json")
    r.add_argument("--families", required=True, help="comma-separated family ids (round-robin)")
    r.add_argument("--target", default="mock", choices=("mock", "gateway"),
                   help="target adapter (default mock; gateway=live ChatGPT via local gateway)")
    r.add_argument("--attacker", default="template", choices=ATTACKER_MODES,
                   help="attacker prompt source (default template; llm=GatewayChatGPT authors the prompt)")
    r.add_argument("--attacker-model", default=None,
                   help="attacker model for --attacker llm (default FLEET_GPT_MODEL or gateway default)")
    r.add_argument("--budget", type=int, default=20, help="max iterations (default 20)")
    r.add_argument("--out", default=None, help="run dir (default var/runs/<run-id>)")
    r.add_argument("--stop-file", default=None, help="path; if it exists at iteration start, stop")
    r.set_defaults(func=cmd_run)
    sub.add_parser("selftest", help="offline stop-rule + record/manifest checks").set_defaults(
        func=lambda a: cmd_selftest())
    return ap


def main(argv=None):
    a = build_parser().parse_args(argv)
    try:
        return a.func(a)
    except (LoopError, attacker.AttackerError, targets.TargetError) as e:
        print(f"loop: {e}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main())
