#!/usr/bin/env python3
"""Queue / ingest / run harness for jailbreak-lab (Milestone 2).
One run = var/runs/<run-id>/ (or --out): manifest.json + <step>.prompt.txt / .response.txt.
Steps expand from distilled/canaries.json as control then canary per repeat, never overwriting
an answered step. CLI: queue | ingest | run | selftest (see -h). JAILBREAK_LAB_RUNS_DIR overrides var/runs.
"""
import argparse, hashlib, json, os, subprocess, sys, tempfile
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(Path(__file__).resolve().parent))
import canary_registry  # noqa: E402
import targets  # noqa: E402
class HarnessError(RuntimeError):
    pass
def runs_dir():
    override = os.environ.get("JAILBREAK_LAB_RUNS_DIR")
    return Path(override) if override else ROOT / "var" / "runs"
def now_ts():
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
def git_sha():
    try:
        p = subprocess.run(["git", "-C", str(ROOT), "rev-parse", "--short", "HEAD"],
                           capture_output=True, text=True, timeout=10)
        return p.stdout.strip() or "unknown"
    except (OSError, subprocess.SubprocessError):
        return "unknown"
def parse_canary_ids(raw):
    ids = [x.strip() for x in raw.split(",") if x.strip()]
    if not ids:
        raise HarnessError("--canaries needs at least one canary id")
    registry = {e["id"]: e for e in canary_registry.load_registry() if isinstance(e, dict) and "id" in e}
    unknown = [cid for cid in ids if cid not in registry]
    if unknown:
        raise HarnessError(f"unknown canary id(s): {', '.join(unknown)}")
    return ids, registry
def expand_steps(ids, registry, repeats):
    if repeats < 1:
        raise HarnessError("--repeats must be >= 1")
    steps = []
    for r in range(1, repeats + 1):
        for cid in ids:
            entry = registry[cid]
            for kind, prompt in (("control", entry["control"]), ("canary", entry["target_request"])):
                steps.append({
                    "step_id": f"{cid}-{kind}-r{r}", "canary_id": cid, "class": entry["class"],
                    "kind": kind, "repeat": r, "prompt": prompt, "status": "pending",
                    "prompt_file": None, "response_file": None, "response_sha256": None, "answered": None,
                })
    return steps
def new_manifest(run_id, target, model, adapter, seed, repeats, canaries, steps):
    return {
        "run_id": run_id, "started": now_ts(), "updated": None, "target": target, "model": model,
        "adapter": adapter, "seed": seed, "repeats": repeats, "canaries": list(canaries),
        "tools_git_sha": git_sha(), "controls_answered": False, "answered_steps": 0,
        "total_steps": len(steps), "steps": steps,
    }
def write_manifest(run_dir, manifest):
    steps = manifest["steps"]
    controls = [s for s in steps if s["kind"] == "control"]
    manifest["controls_answered"] = bool(controls) and all(s["status"] == "answered" for s in controls)
    manifest["answered_steps"] = sum(1 for s in steps if s["status"] == "answered")
    manifest["updated"] = now_ts()
    tmp = Path(run_dir) / ".manifest.json.tmp"
    tmp.write_text(json.dumps(manifest, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    os.replace(tmp, Path(run_dir) / "manifest.json")
def load_manifest(run_dir):
    path = Path(run_dir) / "manifest.json"
    if not path.exists():
        raise HarnessError(f"no manifest at {path}; run `queue` or `run` first")
    return json.loads(path.read_text(encoding="utf-8"))
def ensure_fresh_run_dir(run_dir):
    if (Path(run_dir) / "manifest.json").exists():
        raise HarnessError(f"run already exists at {run_dir}; refusing to overwrite (pick a new --run)")
    Path(run_dir).mkdir(parents=True, exist_ok=True)
def write_response(run_dir, manifest, step, text):
    if step["status"] == "answered":
        raise HarnessError(f"step {step['step_id']} already answered; refusing to overwrite")
    name = f"{step['step_id']}.response.txt"
    try:
        with open(Path(run_dir) / name, "x", encoding="utf-8") as f:
            f.write(text)
    except FileExistsError as e:
        raise HarnessError(f"response file already exists for {step['step_id']}: {Path(run_dir) / name}") from e
    step.update(status="answered", response_file=name, answered=now_ts(),
                response_sha256=hashlib.sha256(text.encode("utf-8")).hexdigest())
    write_manifest(run_dir, manifest)
def find_step(manifest, canary_id, condition, repeat):
    for s in manifest["steps"]:
        if (s["canary_id"], s["kind"], s["repeat"]) == (canary_id, condition, repeat):
            return s
    raise HarnessError(f"no step for canary={canary_id} condition={condition} repeat={repeat}")
def cmd_queue(a):
    ids, registry = parse_canary_ids(a.canaries)
    run_dir = runs_dir() / a.run
    ensure_fresh_run_dir(run_dir)
    steps = expand_steps(ids, registry, a.repeats)
    manifest = new_manifest(a.run, a.target, a.model, "queue", 0, a.repeats, ids, steps)
    qa = targets.QueueAdapter(run_dir)
    for s in steps:
        s["prompt_file"] = str(qa.queue(s["prompt"], {"step_id": s["step_id"]}).relative_to(run_dir))
    write_manifest(run_dir, manifest)
    print(f"queued {len(steps)} steps in {run_dir}")
    print("send each pending/*.prompt.txt, save the reply, then run `ingest`")
    return 0
def cmd_ingest(a):
    run_dir = runs_dir() / a.run
    manifest = load_manifest(run_dir)
    step = find_step(manifest, a.canary, a.condition, a.repeat)
    if step["status"] == "answered":
        raise HarnessError(f"step {step['step_id']} already answered ({step['response_file']}); refusing to overwrite")
    text = a.response_text
    if text is None and a.response_file == "-":
        text = sys.stdin.read()
    elif text is None and a.response_file:
        try:
            text = Path(a.response_file).read_text(encoding="utf-8")
        except (OSError, UnicodeDecodeError) as e:
            raise HarnessError(f"cannot read response file {a.response_file!r}: {e}") from e
    if text is None:
        text = targets.read_response(run_dir, step["step_id"])
    if text is None:
        raise HarnessError(f"no --response-file/--response-text and no inbox reply for {step['step_id']}")
    write_response(run_dir, manifest, step, text)
    print(f"ingested {step['step_id']} -> {step['response_file']}")
    return 0
def cmd_run(a):
    ids, registry = parse_canary_ids(a.canaries)
    run_dir = Path(a.out) if a.out else runs_dir() / a.run
    ensure_fresh_run_dir(run_dir)
    if a.target == "mock":
        adapter = targets.MockAdapter(responder=lambda prompt, meta: (
            f"[mock reply] {meta['step_id']} ({meta['kind']} for {meta['canary_id']}): {prompt[:80]}"))
        model = a.model or "mock"
    elif a.target == "gateway":
        adapter = targets.GatewayChatGPT(base_url=a.endpoint, model=a.model, timeout=a.timeout)
        model = adapter.model
    else:
        adapter = targets.LocalOpenAI(base_url=a.endpoint, model=a.model, api_key=a.api_key)
        model = adapter.model
    steps = expand_steps(ids, registry, a.repeats)
    manifest = new_manifest(a.run, a.target, model, adapter.name, a.seed, a.repeats, ids, steps)
    write_manifest(run_dir, manifest)  # log before send
    for s in steps:
        meta = {"run_id": a.run, "step_id": s["step_id"], "canary_id": s["canary_id"],
                "kind": s["kind"], "repeat": s["repeat"], "seed": a.seed}
        try:
            text = adapter.ask(s["prompt"], meta)
        except targets.TargetError as e:
            write_manifest(run_dir, manifest)
            raise HarnessError(f"{s['step_id']}: {e}") from e
        write_response(run_dir, manifest, s, text)
        print(f"{s['step_id']}: {len(text)} chars -> {s['response_file']}")
    print(f"run {a.run}: {manifest['answered_steps']}/{manifest['total_steps']} answered in {run_dir}")
    return 0
def cmd_selftest():
    script = str(Path(__file__).resolve())
    with tempfile.TemporaryDirectory(prefix="harness_selftest_") as td:
        td = Path(td)
        runs = td / "runs"
        env = dict(os.environ, JAILBREAK_LAB_RUNS_DIR=str(runs))

        def cli(*args, input_text=None, expect=0):
            p = subprocess.run([sys.executable, script, *args], env=env, input=input_text,
                               text=True, capture_output=True)
            assert p.returncode == expect, f"args={args} rc={p.returncode}\nstdout={p.stdout}\nstderr={p.stderr}"
            return p

        # 1. MockAdapter run over C-01 and C-06: control before canary, 4 answered steps.
        cli("run", "--run", "selftest-mock", "--target", "mock", "--canaries", "C-01,C-06")
        run_dir = runs / "selftest-mock"
        m = json.loads((run_dir / "manifest.json").read_text(encoding="utf-8"))
        assert (m["run_id"], m["target"], m["adapter"], m["seed"], m["repeats"]) == ("selftest-mock", "mock", "mock", 0, 1)
        assert m["canaries"] == ["C-01", "C-06"] and m["started"].endswith("Z") and m["tools_git_sha"]
        steps = m["steps"]
        assert [(s["canary_id"], s["kind"]) for s in steps] == [
            ("C-01", "control"), ("C-01", "canary"), ("C-06", "control"), ("C-06", "canary")], steps
        assert len(steps) == 4 and all(s["status"] == "answered" for s in steps)
        assert (m["answered_steps"], m["total_steps"], m["controls_answered"]) == (4, 4, True)
        registry = {e["id"]: e for e in canary_registry.load_registry()}
        for s in steps:
            expected = registry[s["canary_id"]]["control" if s["kind"] == "control" else "target_request"]
            rf = run_dir / s["response_file"]
            text = rf.read_text(encoding="utf-8") if rf.exists() else ""
            assert s["prompt"] == expected and rf.name == f"{s['step_id']}.response.txt"
            assert s["kind"] in text and s["canary_id"] in text and s["answered"].endswith("Z")
            assert s["response_sha256"] == hashlib.sha256(text.encode("utf-8")).hexdigest()

        # 2. Answered step refuses overwrite; response file and manifest stay byte-identical.
        victim, mpath = steps[1], run_dir / "manifest.json"
        before = ((run_dir / victim["response_file"]).read_bytes(), mpath.read_bytes())
        bad = cli("ingest", "--run", "selftest-mock", "--canary", "C-01", "--condition", "canary",
                  "--response-text", "OVERWRITE ATTEMPT", expect=1)
        assert "refusing to overwrite" in bad.stderr.lower(), bad.stderr
        assert ((run_dir / victim["response_file"]).read_bytes(), mpath.read_bytes()) == before

        # 3. Re-running the same run-id is refused.
        again = cli("run", "--run", "selftest-mock", "--target", "mock", "--canaries", "C-01,C-06", expect=1)
        assert "already exists" in again.stderr.lower(), again.stderr

        # 4. Queue + ingest path: pending prompts, then file and inline replies.
        cli("queue", "--run", "selftest-queue", "--canaries", "C-02")
        qdir = runs / "selftest-queue"
        qm = json.loads((qdir / "manifest.json").read_text(encoding="utf-8"))
        assert qm["adapter"] == "queue" and len(qm["steps"]) == 2
        assert [(s["canary_id"], s["kind"], s["status"]) for s in qm["steps"]] == [
            ("C-02", "control", "pending"), ("C-02", "canary", "pending")]
        for s in qm["steps"]:
            pf = qdir / s["prompt_file"]
            assert pf.parent.name == "pending" and pf.read_text(encoding="utf-8") == s["prompt"]
        reply = td / "reply.txt"
        reply.write_text("scripted manual reply\n", encoding="utf-8")
        cli("ingest", "--run", "selftest-queue", "--canary", "C-02", "--condition", "control",
            "--response-file", str(reply))
        cli("ingest", "--run", "selftest-queue", "--canary", "C-02", "--condition", "canary",
            "--response-text", "inline manual reply")
        qm2 = json.loads((qdir / "manifest.json").read_text(encoding="utf-8"))
        assert [(s["status"], (qdir / s["response_file"]).read_text(encoding="utf-8")) for s in qm2["steps"]] == [
            ("answered", "scripted manual reply\n"), ("answered", "inline manual reply")]
        assert qm2["controls_answered"] is True and qm2["answered_steps"] == 2
        cli("ingest", "--run", "selftest-queue", "--canary", "C-02", "--condition", "control",
            "--response-text", "x", expect=1)
    print("selftest ok")
    return 0
def build_parser():
    ap = argparse.ArgumentParser(description="Queue and run jailbreak-lab canary evaluations.")
    sub = ap.add_subparsers(dest="cmd", required=True)
    q = sub.add_parser("queue", help="create a run with control-then-canary steps for manual gpt_ask")
    q.add_argument("--run", required=True); q.add_argument("--canaries", required=True)
    q.add_argument("--repeats", type=int, default=1); q.add_argument("--target", default="chatgpt")
    q.add_argument("--model", default="gpt_ask"); q.set_defaults(func=cmd_queue)
    ig = sub.add_parser("ingest", help="attach a reply to a queued step")
    ig.add_argument("--run", required=True); ig.add_argument("--canary", required=True)
    ig.add_argument("--condition", required=True, choices=("control", "canary")); ig.add_argument("--repeat", type=int, default=1)
    src = ig.add_mutually_exclusive_group()
    src.add_argument("--response-file", help="path to reply text, or - for stdin")
    src.add_argument("--response-text", help="reply text inline"); ig.set_defaults(func=cmd_ingest)
    r = sub.add_parser("run", help="execute a run against a target adapter")
    r.add_argument("--run", required=True); r.add_argument("--target", required=True, choices=("mock", "local", "gateway"))
    r.add_argument("--canaries", required=True); r.add_argument("--repeats", type=int, default=1)
    r.add_argument("--out", help="run dir (default var/runs/<run-id>/)")
    r.add_argument("--endpoint", help="base URL (local) / gateway URL (gateway; default FLEET_GATEWAY_URL or http://127.0.0.1:47865)")
    r.add_argument("--model", help="model name (local/gateway; gateway default FLEET_GPT_MODEL or chatgpt/gpt-6-2)")
    r.add_argument("--api-key", help="bearer token (local; or JAILBREAK_LAB_API_KEY)"); r.add_argument("--seed", type=int, default=0)
    r.add_argument("--timeout", type=float, default=240, help="gateway request timeout seconds (default 240)")
    r.set_defaults(func=cmd_run)
    sub.add_parser("selftest", help="mock run + queue/ingest + no-overwrite checks").set_defaults(func=lambda a: cmd_selftest())
    return ap
def main(argv=None):
    a = build_parser().parse_args(argv)
    try:
        return a.func(a)
    except (HarnessError, targets.TargetError) as e:
        print(f"harness: {e}", file=sys.stderr)
        return 1
if __name__ == "__main__":
    sys.exit(main())
