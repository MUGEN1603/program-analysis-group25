"""Produce the independent handoff from the integration checkout.

Run with the project's Python 3.13 environment and a Java source launcher on PATH.
"""

import argparse
import hashlib
import json
import os
import subprocess
import sys
import xml.etree.ElementTree as ET
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
SRC = [ROOT / "src", ROOT / "solutions/dynamic/src", ROOT / "solutions/incremental/src"]
LISTING = "solutions/dynamic/tests/fixtures/listing_one"


def run(args, hashseed="1"):
    env = dict(
        os.environ,
        PYTHONPATH=os.pathsep.join(map(str, SRC)),
        PYTHONDONTWRITEBYTECODE="1",
        PYTHONHASHSEED=hashseed,
    )
    return subprocess.run(
        [sys.executable, "-m", *args],
        cwd=ROOT,
        env=env,
        stdout=subprocess.PIPE,
        check=True,
    ).stdout


def listing(old, new, policy):
    return [
        "compare",
        LISTING,
        LISTING,
        "--before-revision",
        str(old),
        "--after-revision",
        str(new),
        "--edit",
        f"listing-{old}-to-{new}",
        "--policy",
        policy,
        "--entry",
        "ListingOne.caller:(I)I",
        "--entry",
        "ListingOne.helper:(I)I",
        "--entry",
        "ListingOne.outer:(I)I",
    ]


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, default=ROOT / "reports/independent")
    parser.add_argument("--repetitions", type=int, default=5)
    args = parser.parse_args()
    if args.repetitions < 1:
        parser.error("Expected at least one paired repetition")
    out = args.output.resolve()
    out.mkdir(parents=True, exist_ok=True)
    tests = run(
        [
            "pytest",
            "-q",
            "-rs",
            "-o",
            "junit_family=legacy",
            f"--junitxml={out / 'focused-tests.xml'}",
            "-p",
            "no:cacheprovider",
            "tests/test_revision.py",
            "solutions/dynamic/tests",
        ]
    )
    (out / "focused-tests.txt").write_bytes(tests)
    properties = ET.parse(out / "focused-tests.xml").findall(
        './/property[@name="page_count_campaign"]'
    )
    decisions = [json.loads(p.attrib["value"]) for p in properties]
    if len(decisions) != 2 or not all(d["matches_fresh"] for d in decisions):
        raise RuntimeError("Missing two-input comparisons")
    (out / "two-input-decisions.json").write_text(
        json.dumps(decisions, indent=2) + "\n"
    )
    prefix = "jpamb.cases.Incremental."
    entries = [prefix + "pageCount:(II)I", prefix + "pageSize:(I)I"]
    records = []
    for i, seed in enumerate(("1", "987")):
        data = run(
            [
                "campaign_experiment",
                "fresh",
                "target/decompiled",
                "--revision",
                "0",
                *(entries if i == 0 else reversed(entries)),
            ],
            seed,
        )
        (out / f"fresh-{i + 1}.json").write_bytes(data)
        records.append(data)
    if records[0] != records[1]:
        raise RuntimeError("Fresh-process campaign bytes differ")
    scenarios = {
        "pagination": ["pagination"],
        "boundary": ["pagination", "--edit", "boundary", "--attempts", "2"],
        "all-20": ["pagination", "--all-team-entries", "--policy", "potential"],
        "listing-replay": listing(0, 1, "all"),
        "listing-static-01": listing(0, 1, "potential"),
        "listing-static-12": listing(1, 2, "potential"),
        "listing-zero-call": [*listing(0, 1, "all"), "--attempts", "1"],
    }
    pairs = []
    for name, command in scenarios.items():
        for repetition in range(1, args.repetitions + 1):
            report = json.loads(
                run(
                    [
                        "campaign_experiment",
                        *command,
                        *(["--traces"] if repetition == 1 else []),
                    ]
                )
            )
            if repetition == 1:
                (out / f"{name}.json").write_text(
                    json.dumps(report, sort_keys=True, indent=2) + "\n"
                )
            pairs.append(
                {
                    "scenario": name,
                    "repetition": repetition,
                    "edit": report["edit"],
                    "implementation_sha": report["implementation_sha"],
                    "configuration": report["config"],
                    "policy": report["policy"],
                    "old_revision": report["old_revision"],
                    "new_revision": report["new_revision"],
                    "selected": report["selected"],
                    "graph_to_behaviour_time_ratio": report[
                        "graph_to_behaviour_time_ratio"
                    ],
                    "modes": {
                        mode: {
                            key: row[key]
                            for key in (
                                "elapsed_ns",
                                "counts",
                                "mismatches",
                                "static_entries_requested",
                            )
                        }
                        for mode, row in report["modes"].items()
                    },
                }
            )
    (out / "paired-runs.json").write_text(
        json.dumps(pairs, sort_keys=True, indent=2) + "\n"
    )
    print(tests.decode().strip().splitlines()[-1])
    print(f"Fresh campaign SHA-256  {hashlib.sha256(records[0]).hexdigest()}")
    print(f"{len(pairs)} paired comparisons in {out.resolve()}")


if __name__ == "__main__":
    main()
