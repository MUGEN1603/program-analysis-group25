"""Run full, call-graph and behaviour-based invalidation on every edit.

The program after an edit is the revised method and the copies of its callers
from ``Incremental`` (see ``revisions.py``), with all other methods at Rev0.
One JSON line per edit and repetition.
"""

import argparse
import copy
import json
import re
import sys
import traceback
from pathlib import Path
from tempfile import TemporaryDirectory

import larger
from campaign import Config
from campaign_experiment import compare
from campaign_snapshot import Snapshot

ROOT = Path(__file__).resolve().parents[1]
CLASS = ROOT / "target/decompiled/jpamb/cases/Incremental.json"
EDITS = ROOT / "experiments/edits.json"
REVISION = r"Rev[1-9]\d*$"


def revised(raw: dict, edit: dict) -> dict[str, dict]:
    suffix = f"Rev{edit['revision']}"
    names = {edit["method"] + suffix: edit["method"] + "Rev0"}
    for caller in edit["callers"]:
        names[f"{caller}_{edit['method']}{suffix}"] = caller + "Rev0"
    out = {}
    for method in raw["methods"]:
        if method["name"] in names:
            m = copy.deepcopy(method)
            m["name"] = names[m["name"]]
            for op in m["code"]["bytecode"]:
                if op["opr"] == "invoke" and op["method"].get("name") in names:
                    op["method"]["name"] = names[op["method"]["name"]]
            out[m["name"]] = m
    return out


def write_program(folder: Path, raw: dict, edit: dict | None, copies: int) -> Path:
    rev0 = [m for m in raw["methods"] if not re.search(REVISION, m["name"])]
    methods = rev0
    if edit:
        new = revised(raw, edit)
        methods = [new.get(m["name"], m) for m in rev0]
    one = dict(raw)
    one["methods"] = methods
    if copies:
        originals = [m for m in rev0 if m["name"].endswith("Rev0")]
        one = larger.build(one, originals, copies)
    folder.mkdir(parents=True)
    (folder / "Incremental.json").write_text(json.dumps(one))
    return folder


def confirmed(outcomes):
    return {
        k: sorted(e for e, s in row.items() if s == "confirmed")
        for k, row in outcomes.items()
    }


def row(edit, repetition, report, key):
    old, new = report["static"]["old"].get(key), report["static"]["new"].get(key)
    return {
        **edit,
        "repetition": repetition,
        "summary_changed": old != new,
        "affected": len(report["affected"]),
        "discrepancies": len(report["discrepancies"]),
        "confirmed": confirmed(report["outcomes"]),
        "modes": {
            mode: {
                "ms": v["elapsed_ns"] / 1e6,
                "work_ms": v["work_ns"] / 1e6,
                "static_ms": v["static_ns"] / 1e6,
                "replay_ms": v["replay_ns"] / 1e6,
                "fuzz_ms": v["fuzz_ns"] / 1e6,
                "static": v["static_entries_requested"],
                "rerun": v["counts"]["campaigns_rerun"],
                "reused": v["counts"]["campaigns_reused"],
                "replays": v["counts"]["call_replays"],
                "mismatches": v["mismatches"],
            }
            for mode, v in report["modes"].items()
        },
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--repetitions", type=int, default=5)
    parser.add_argument("--only", help="run only edits whose ID starts with this")
    parser.add_argument(
        "--copies",
        type=int,
        default=0,
        help="run on the larger program with this many copies of each method",
    )
    parser.add_argument("--output", type=Path, default=ROOT / "results/edits.jsonl")
    args = parser.parse_args()

    raw = json.loads(CLASS.read_text())
    todo = [
        e
        for e in json.loads(EDITS.read_text())
        if not args.only or e["id"].startswith(args.only)
    ]
    args.output.parent.mkdir(parents=True, exist_ok=True)
    config = Config()
    failed = 0
    with TemporaryDirectory() as tmp, args.output.open("w") as out:
        before = write_program(Path(tmp) / "rev0", raw, None, args.copies)
        view = Snapshot.load(before, 0)
        selected = {k for k, p in view.physical.items() if "Rev0:" in p}
        key_of = {p.split(".")[-1].split(":")[0]: k for k, p in view.physical.items()}
        base = Path(tmp) / "base"
        base.mkdir()
        report = compare(
            before, before, 0, 0, selected, config, "potential", "none", False, base
        )
        out.write(json.dumps({"baseline": confirmed(report["outcomes"])}) + "\n")
        for n, edit in enumerate(todo, 1):
            after = write_program(Path(tmp) / edit["id"], raw, edit, args.copies)
            for repetition in range(1, args.repetitions + 1):
                scratch = Path(tmp) / f"{edit['id']}-{repetition}"
                scratch.mkdir()
                try:
                    report = compare(
                        before,
                        after,
                        0,
                        0,
                        selected,
                        config,
                        "potential",
                        edit["id"],
                        False,
                        scratch,
                    )
                    line = row(
                        edit, repetition, report, key_of[edit["method"] + "Rev0"]
                    )
                except Exception as e:  # noqa: BLE001
                    failed += 1
                    line = {
                        **edit,
                        "repetition": repetition,
                        "error": f"{type(e).__name__}: {e}",
                    }
                    traceback.print_exc(file=sys.stderr)
                out.write(json.dumps(line) + "\n")
                out.flush()
            print(f"[{n}/{len(todo)}] {edit['id']}: {edit['change']}", file=sys.stderr)
    print(f"{len(todo)} edits, {failed} failed runs -> {args.output}", file=sys.stderr)
    return int(failed > 0)


if __name__ == "__main__":
    raise SystemExit(main())
