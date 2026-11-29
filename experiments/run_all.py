"""Run the whole evaluation and write the results to results/."""

import argparse
import json
import os
import re
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
RESULTS = ROOT / "results"
PATHS = ["src", "solutions/dynamic/src", "solutions/incremental/src", "experiments"]
TESTS = [
    "solutions/dynamic/tests",
    "solutions/incremental/tests/test_abstractions.py",
    "solutions/incremental/tests/test_state.py",
    "solutions/incremental/tests/test_summary.py",
    "tests/test_revision.py",
]


def run(*command):
    env = dict(
        os.environ,
        PYTHONPATH=os.pathsep.join(str(ROOT / p) for p in PATHS),
        PYTHONHASHSEED="1",
    )
    print("$", *command, flush=True)
    subprocess.run([sys.executable, *command], cwd=ROOT, env=env, check=True)


def validation():
    out = subprocess.run(
        ["uv", "run", "-q", "pytest", "-q", "tests/test_cases.py"],
        cwd=ROOT / "solutions/incremental",
        capture_output=True,
        text=True,
        check=False,
    ).stdout
    counts = {word: int(n) for n, word in re.findall(r"(\d+) (passed|failed)", out)}
    passed, failed = counts.get("passed", 0), counts.get("failed", 0)
    return f"JPAMB validation: {passed} of {passed + failed} methods pass"


def report(name, summary):
    lines = [f"{name}: {summary['edits']} edits"]
    lines.append(
        f"  RQ1 same results as full re-analysis: {summary['rq1_same_as_full']}"
    )
    for mode, t in summary["rq2_totals"].items():
        lines.append(
            f"  RQ2 {mode}: {t['static']} summaries, {t['rerun']} methods fuzzed, {t['replays']} replays"
        )
    for t in summary["rq2_tests"]:
        lines.append(
            f"  RQ2 {t['pair']}: {t['median_a_ms']:.1f} vs {t['median_b_ms']:.1f} ms, "
            f"{t['median_speedup']:.2f}x, W={t['W']:.0f}, p={t['p']:.2g}"
        )
    for t in summary["rq2_work_tests"]:
        lines.append(
            f"  RQ2 analysis and fuzzing only, {t['pair']}: {t['median_a_ms']:.1f} vs "
            f"{t['median_b_ms']:.1f} ms, {t['median_speedup']:.2f}x, W={t['W']:.0f}, "
            f"p={t['p']:.2g}"
        )
    for mode, t in summary["rq2_time_parts_ms"].items():
        lines.append(
            f"  RQ2 {mode}, total over the edits: summaries {t['static']:.0f} ms, "
            f"replays {t['replay']:.0f} ms, fuzzing {t['fuzz']:.0f} ms"
        )
    for r in summary["rq3_rules"]:
        lines.append(
            f"  RQ3 {r['rule']} ({r['edits']} edits): summaries {r['graph_static']} vs "
            f"{r['behaviour_static']}, methods fuzzed {r['graph_rerun']} vs {r['behaviour_rerun']} "
            "(call graph vs behaviour-based)"
        )
    return lines


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--spotbugs", type=Path)
    parser.add_argument("--infer", default="infer")
    parser.add_argument("--repetitions", type=int, default=5)
    parser.add_argument("--copies", type=int, default=9)
    parser.add_argument("--larger-repetitions", type=int, default=3)
    args = parser.parse_args()

    run("-m", "pytest", "-q", *TESTS)
    run("experiments/run_edits.py", "--repetitions", str(args.repetitions))
    run("experiments/stats.py")
    run(
        "experiments/run_edits.py",
        "--copies",
        str(args.copies),
        "--repetitions",
        str(args.larger_repetitions),
        "--output",
        "results/larger.jsonl",
    )
    run("experiments/stats.py", "results/larger.jsonl")
    tools = ["experiments/tools.py", "--infer", args.infer]
    if args.spotbugs:
        tools += ["--spotbugs", str(args.spotbugs)]
    run(*tools)

    lines = [validation()]
    lines += report("100 edits", json.loads((RESULTS / "summary.json").read_text()))
    lines += report(
        f"larger program ({args.copies} copies)",
        json.loads((RESULTS / "larger-summary.json").read_text()),
    )
    for name, t in json.loads((RESULTS / "tools.json").read_text()).items():
        if "skipped" in t:
            lines.append(f"{name}: skipped, {t['skipped']}")
        else:
            lines.append(
                f"{name}: reports {t['introduced_bugs_found']} of {t['introduced_bugs']} "
                f"introduced bugs, {t['edits_with_new_warnings']} edits with new warnings"
            )
    (RESULTS / "results.txt").write_text("\n".join(lines) + "\n")
    print("\n".join(lines))


if __name__ == "__main__":
    main()
