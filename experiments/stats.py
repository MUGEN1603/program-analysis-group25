"""Answer RQ1-RQ3 from ``results/edits.jsonl`` written by ``run_edits.py``.

For each edit we take the median time of its repetitions, so every edit counts
once. Times of two modes on the same edit are paired, and we do not assume they
are normally distributed, so we compare them with a Wilcoxon signed-rank test.
"""

import argparse
import json
from collections import defaultdict
from pathlib import Path
from statistics import median

from scipy.stats import wilcoxon

ROOT = Path(__file__).resolve().parents[1]
MODES = ("full", "graph", "behaviour")
PARTS = ("work", "static", "replay", "fuzz")
NAMES = {"full": "Full", "graph": "Call graph", "behaviour": "Behaviour-based"}


def rule(first):
    """The proposal's three edit rules."""
    if first["kind"] == "refactor":
        return "restructure"
    return "change summary" if first["summary_changed"] else "same summary"


def load(path):
    runs = defaultdict(list)
    for line in path.read_text().splitlines():
        r = json.loads(line)
        if "baseline" in r:
            continue
        runs[r["id"]].append(r)
    edits, failed = [], []
    for edit, rs in runs.items():
        if any("error" in r for r in rs):
            failed.append(
                (edit, rs[0]["change"], next(r["error"] for r in rs if "error" in r))
            )
            continue
        first = rs[0]
        edits.append(
            {
                "edit": edit,
                "rule": rule(first),
                "correct": all(
                    not r["discrepancies"]
                    and not any(r["modes"][m]["mismatches"] for m in MODES)
                    for r in rs
                ),
                **{f"{m}_ms": median(r["modes"][m]["ms"] for r in rs) for m in MODES},
                **{
                    f"{m}_{part}_ms": median(r["modes"][m][f"{part}_ms"] for r in rs)
                    for m in MODES
                    for part in PARTS
                },
                **{
                    f"{m}_{k}": first["modes"][m][k]
                    for m in MODES
                    for k in ("static", "rerun", "replays")
                },
            }
        )
    return edits, failed


def test(edits, a, b, time="ms"):
    x = [e[f"{a}_{time}"] for e in edits]
    y = [e[f"{b}_{time}"] for e in edits]
    res = wilcoxon(x, y)
    faster = sum(i > j for i, j in zip(x, y))
    return {
        "pair": f"{NAMES[a]} vs {NAMES[b]}",
        "n": len(x),
        "median_a_ms": median(x),
        "median_b_ms": median(y),
        "median_speedup": median(i / j for i, j in zip(x, y)),
        "b_faster_on": faster,
        "W": float(res.statistic),
        "p": float(res.pvalue),
    }


def per_rule(edits):
    groups = defaultdict(list)
    for e in edits:
        groups[e["rule"]].append(e)
    rows = []
    for name in ("restructure", "same summary", "change summary"):
        g = groups.get(name, [])
        if not g:
            continue
        rows.append(
            {
                "rule": name,
                "edits": len(g),
                **{f"{m}_static": sum(e[f"{m}_static"] for e in g) for m in MODES},
                **{f"{m}_rerun": sum(e[f"{m}_rerun"] for e in g) for m in MODES},
                **{f"{m}_ms": median(e[f"{m}_ms"] for e in g) for m in MODES},
            }
        )
    return rows


def latex(tests, rules):
    lines = [
        r"\begin{tabular}{lrrrrrr}",
        r"\toprule",
        r"Rule & Edits & \multicolumn{3}{c}{Methods fuzzed} & \multicolumn{2}{c}{Median ms} \\",
        r" & & Full & Call graph & Behaviour & Call graph & Behaviour \\",
        r"\midrule",
    ]
    for r in rules:
        lines.append(
            f"{r['rule']} & {r['edits']} & {r['full_rerun']} & {r['graph_rerun']} & "
            f"{r['behaviour_rerun']} & {r['graph_ms']:.1f} & {r['behaviour_ms']:.1f} \\\\"
        )
    lines += [r"\bottomrule", r"\end{tabular}", ""]
    for t in tests:
        lines.append(
            f"% {t['pair']}: n={t['n']}, medians {t['median_a_ms']:.1f} vs "
            f"{t['median_b_ms']:.1f} ms, speed-up {t['median_speedup']:.2f}x, "
            f"W={t['W']:.0f}, p={t['p']:.2g}"
        )
    return "\n".join(lines) + "\n"


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "input", type=Path, nargs="?", default=ROOT / "results/edits.jsonl"
    )
    args = parser.parse_args()
    edits, failed = load(args.input)
    tests = [test(edits, "graph", "behaviour"), test(edits, "full", "behaviour")]
    work = [
        test(edits, "graph", "behaviour", "work_ms"),
        test(edits, "full", "behaviour", "work_ms"),
        test(edits, "full", "graph", "work_ms"),
    ]
    rules = per_rule(edits)
    summary = {
        "edits": len(edits) + len(failed),
        "failed": [{"edit": e, "change": c, "error": x} for e, c, x in failed],
        "rq1_same_as_full": sum(e["correct"] for e in edits),
        "rq2_totals": {
            m: {
                k: sum(e[f"{m}_{k}"] for e in edits)
                for k in ("static", "rerun", "replays")
            }
            for m in MODES
        },
        "rq2_tests": tests,
        "rq2_work_tests": work,
        "rq2_time_parts_ms": {
            m: {part: sum(e[f"{m}_{part}_ms"] for e in edits) for part in PARTS}
            for m in MODES
        },
        "rq3_rules": rules,
    }
    out = args.input.parent
    # edits.jsonl -> summary.json, larger.jsonl -> larger-summary.json, and so on
    prefix = "" if args.input.stem == "edits" else args.input.stem + "-"
    (out / f"{prefix}summary.json").write_text(json.dumps(summary, indent=2) + "\n")
    (out / f"{prefix}table.tex").write_text(latex(tests, rules))
    print(json.dumps(summary, indent=2))


if __name__ == "__main__":
    main()
