"""Add the cases that target/stats/benchmark.sexp does not cover yet."""

import argparse
from collections import OrderedDict
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import jpamb
import jpamb.interpret
import sexpr
from jpamb.case import Control, Coverage

ROOT = Path(__file__).resolve().parents[1]
TOOL = ROOT / "solutions/dynamic/.venv/bin/dynamic-interpreter"


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--tool", type=Path, default=TOOL)
    parser.add_argument("--limit", type=int, help="add at most this many cases")
    args = parser.parse_args()

    suite, eff = jpamb.setup()
    benchmark = suite.benchmark(eff=eff)
    config = jpamb.interpret.Config.from_cmd(
        (str(args.tool),),
        experiments=[],
        max_steps=100,
        timeout=5.0,
        eff=eff,
        abstract=False,
    )
    missing = [
        c for c in suite.cases(eff=eff) if c.experiment not in benchmark.experiments
    ][: args.limit]

    def control(case):
        result = config.run_experiment(case.experiment, workdir=suite.workdir, eff=eff)
        if result.response is None:
            return None
        reachable = {step.pc for step in result.response.steps}
        coverage = OrderedDict(
            (m, Coverage(reachable={pc.offset for pc in reachable if pc.method == m}))
            for m in sorted({pc.method for pc in reachable})
        )
        return Control(coverage=coverage, results={case.result})

    with ThreadPoolExecutor(4) as pool:
        controls = list(pool.map(control, missing))
    failed = 0
    for case, found in zip(missing, controls):
        if found is None:
            failed += 1
        else:
            benchmark[case.experiment] = found
    suite.benchmark_file.write_text(sexpr.pretty(sexpr.sexpr(benchmark), indent=2))
    print(f"{len(missing) - failed} cases added, {failed} without a response")
    return int(failed > 0)


if __name__ == "__main__":
    raise SystemExit(main())
