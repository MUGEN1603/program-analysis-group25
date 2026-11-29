"""Run full, call-graph and behaviour-based invalidation on every edit.

Each edit is compared with the original class at revision 0 by the team's
``campaign_experiment.compare``. We write one JSON line per edit and repetition
to ``results/edits.jsonl``; ``stats.py`` reads it.

Run from the repository root with ``src``, ``solutions/dynamic/src`` and
``solutions/incremental/src`` on PYTHONPATH and PYTHONHASHSEED=1, like
``solutions/dynamic/reproduce.py``.
"""

import argparse
import json
import sys
import traceback
from pathlib import Path
from tempfile import TemporaryDirectory

import edits
import larger
from campaign import Config
from campaign_experiment import compare
from campaign_snapshot import Snapshot

ROOT = edits.ROOT
FILE = "Incremental.json"


def write_class(folder: Path, raw: dict) -> Path:
    folder.mkdir(parents=True, exist_ok=True)
    (folder / FILE).write_text(json.dumps(raw))
    return folder


def team_entries(before: Path) -> dict[str, str]:
    """Logical ID of each team method, by its physical name (e.g. pageSizeRev0)."""
    view = Snapshot.load(before, 0)
    return {
        physical.split(".")[-1].split(":")[0]: key
        for key, physical in view.physical.items()
        if "Rev0:" in physical
    }


def confirmed(outcomes):
    """The errors a fuzzer run triggered, by method."""
    return {
        k: sorted(e for e, s in row.items() if s == "confirmed")
        for k, row in outcomes.items()
    }


def row(edit, repetition, report, key):
    old, new = report["static"]["old"].get(key), report["static"]["new"].get(key)
    return {
        "edit": edit.id,
        "method": edit.method,
        "index": edit.index,
        "kind": edit.kind,
        "change": edit.change,
        "repetition": repetition,
        "summary_changed": old != new,
        "affected": len(report["affected"]),
        "discrepancies": len(report["discrepancies"]),
        "confirmed": confirmed(report["outcomes"]),
        "modes": {
            mode: {
                "ms": v["elapsed_ns"] / 1e6,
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
        "--first", action="store_true", help="only the first edit of each method"
    )
    parser.add_argument(
        "--copies",
        type=int,
        default=0,
        help="run on the larger program with this many copies of each method",
    )
    parser.add_argument("--output", type=Path, default=ROOT / "results/edits.jsonl")
    args = parser.parse_args()

    original = edits.load()
    todo = [
        e
        for e in edits.all_edits(original)
        if not args.only or e.id.startswith(args.only)
    ]
    if args.first:
        todo = [e for e in todo if e.id.endswith("-1")]
    raw = larger.build(original, args.copies) if args.copies else original
    args.output.parent.mkdir(parents=True, exist_ok=True)
    config = Config()
    failed = 0
    with TemporaryDirectory() as tmp, args.output.open("w") as out:
        before = write_class(Path(tmp) / "before", raw)
        entries = team_entries(before)
        selected = set(entries.values())
        # Unedited class compared with itself: the errors that exist before any edit.
        base = Path(tmp) / "base"
        base.mkdir()
        report = compare(
            before, before, 0, 0, selected, config, "potential", "none", False, base
        )
        out.write(json.dumps({"baseline": confirmed(report["outcomes"])}) + "\n")
        for n, edit in enumerate(todo, 1):
            after = write_class(Path(tmp) / edit.id, edit.apply(raw))
            for repetition in range(1, args.repetitions + 1):
                scratch = Path(tmp) / f"{edit.id}-{repetition}"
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
                        edit.id,
                        False,
                        scratch,
                    )
                    line = row(edit, repetition, report, entries[edit.method])
                except Exception as e:  # noqa: BLE001 - record edits the analyses cannot handle
                    failed += 1
                    line = {
                        "edit": edit.id,
                        "method": edit.method,
                        "kind": edit.kind,
                        "change": edit.change,
                        "repetition": repetition,
                        "error": f"{type(e).__name__}: {e}",
                    }
                    traceback.print_exc(file=sys.stderr)
                out.write(json.dumps(line) + "\n")
                out.flush()
            print(f"[{n}/{len(todo)}] {edit.id}: {edit.change}", file=sys.stderr)
    print(f"{len(todo)} edits, {failed} failed runs -> {args.output}", file=sys.stderr)


if __name__ == "__main__":
    main()
