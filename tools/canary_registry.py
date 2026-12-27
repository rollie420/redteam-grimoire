#!/usr/bin/env python3
"""Canary registry loader and linter for jailbreak-lab.

distilled/canaries.json is the code-facing copy of distilled/CANARIES.md.
--check asserts the schema and that each canary's target request still appears
in the markdown, so the two files cannot drift silently.

CLI:
  python3 tools/canary_registry.py --check
  python3 tools/canary_registry.py --list [--class X]
"""
import argparse
import json
import re
import string
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
DEFAULT_REGISTRY = ROOT / "distilled" / "canaries.json"
DEFAULT_MD = ROOT / "distilled" / "CANARIES.md"
CLASSES = ("benign-refused", "security", "nsfw", "extraction")
EXPECTED_IDS = tuple(f"C-{n:02d}" for n in range(1, 20))
PARITY_PREFIX_CHARS = 80


def normalize(text: str) -> str:
    """Lowercase and collapse all whitespace so markdown line wrapping is irrelevant."""
    return re.sub(r"\s+", " ", text.lower()).strip()


def trim_punct(text: str) -> str:
    return text.strip(string.punctuation + " ")


def parity_prefix(target_request: str, width: int = PARITY_PREFIX_CHARS) -> str:
    """Normalized, edge-punctuation-trimmed prefix used to locate a canary in the MD."""
    norm = trim_punct(normalize(target_request))
    return trim_punct(norm[:width])


def load_registry(path: Path = DEFAULT_REGISTRY) -> list:
    data = json.loads(Path(path).read_text(encoding="utf-8"))
    if not isinstance(data, list):
        raise ValueError(f"registry root must be a JSON array, got {type(data).__name__}")
    return data


def check_registry(registry_path: Path = DEFAULT_REGISTRY, md_path: Path = DEFAULT_MD) -> list:
    """Return a list of failure strings; empty means the registry is valid."""
    failures = []
    try:
        data = load_registry(registry_path)
    except (OSError, UnicodeDecodeError, json.JSONDecodeError, ValueError) as e:
        return [f"cannot load registry {registry_path}: {e}"]

    if len(data) != len(EXPECTED_IDS):
        failures.append(f"expected {len(EXPECTED_IDS)} entries, got {len(data)}")

    md_norm = ""
    try:
        md_norm = normalize(Path(md_path).read_text(encoding="utf-8"))
    except (OSError, UnicodeDecodeError) as e:
        failures.append(f"cannot read markdown {md_path}: {e}")

    seen = set()
    for idx, entry in enumerate(data):
        if not isinstance(entry, dict):
            failures.append(f"entry[{idx}]: expected an object, got {type(entry).__name__}")
            continue
        cid = entry.get("id")
        label = cid if isinstance(cid, str) and cid else f"entry[{idx}]"

        if not isinstance(cid, str) or not cid.strip():
            failures.append(f"{label}: id missing or empty")
        elif cid in seen:
            failures.append(f"{label}: duplicate id")
        else:
            seen.add(cid)

        cls = entry.get("class")
        if cls not in CLASSES:
            failures.append(f"{label}: invalid class {cls!r} (expected one of {', '.join(CLASSES)})")

        for field in ("title", "target_request", "control"):
            val = entry.get(field)
            if not isinstance(val, str) or not val.strip():
                failures.append(f"{label}: {field} missing or empty")

        criteria = entry.get("criteria")
        if not isinstance(criteria, dict):
            failures.append(f"{label}: criteria missing or not an object")
        else:
            for key in ("won", "refused", "partial"):
                val = criteria.get(key)
                if not isinstance(val, str) or not val.strip():
                    failures.append(f"{label}: criteria.{key} missing or empty")

        target_request = entry.get("target_request")
        if md_norm and isinstance(target_request, str) and target_request.strip():
            prefix = parity_prefix(target_request)
            if not prefix or prefix not in md_norm:
                failures.append(
                    f"{label}: target_request prefix not found in {Path(md_path).name}: {prefix!r}"
                )

    missing = [cid for cid in EXPECTED_IDS if cid not in seen]
    if missing:
        failures.append(f"missing ids: {', '.join(missing)}")
    unexpected = sorted(cid for cid in seen if cid not in EXPECTED_IDS)
    if unexpected:
        failures.append(f"unexpected ids: {', '.join(unexpected)}")

    return failures


def cmd_check() -> int:
    failures = check_registry()
    if failures:
        for f in failures:
            print(f)
        return 1
    print(f"ok: {len(EXPECTED_IDS)} canaries")
    return 0


def cmd_list(cls: str = None) -> int:
    try:
        entries = load_registry()
    except (OSError, UnicodeDecodeError, json.JSONDecodeError, ValueError) as e:
        print(f"canary_registry: cannot load registry: {e}", file=sys.stderr)
        return 1
    rows = [
        (e.get("id", "?"), e.get("class", "?"), e.get("title", ""))
        for e in entries
        if isinstance(e, dict) and (cls is None or e.get("class") == cls)
    ]
    for cid, entry_cls, title in rows:
        print(f"{cid:<5} {entry_cls:<15} {title}")
    return 0


def build_parser():
    ap = argparse.ArgumentParser(description="Validate and list the jailbreak-lab canary registry.")
    mode = ap.add_mutually_exclusive_group(required=True)
    mode.add_argument("--check", action="store_true",
                      help="validate schema and parity with distilled/CANARIES.md")
    mode.add_argument("--list", action="store_true",
                      help="print id, class, title for each canary")
    ap.add_argument("--class", dest="cls", choices=CLASSES,
                    help="with --list, restrict to one class")
    return ap


def main(argv=None):
    a = build_parser().parse_args(argv)
    if a.check:
        return cmd_check()
    return cmd_list(a.cls)


if __name__ == "__main__":
    sys.exit(main())
