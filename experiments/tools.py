"""Check which introduced bugs SpotBugs reports.

For every edit we write the edited Incremental.class (see ``classfile.py``),
run SpotBugs on it, and keep the warnings that the unedited class does not
have. ``results/edits.jsonl`` tells us which errors the edit introduced: the
errors the fuzzer confirms after the edit but not before. We then count the
introduced bugs that SpotBugs warns about in the method where they occur.

    python experiments/tools.py --classes <javac -g output> --spotbugs <spotbugs.jar>
"""

import argparse
import json
import subprocess
import tempfile
import xml.etree.ElementTree as ET
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import classfile
import edits

ROOT = edits.ROOT
CLASS = Path("jpamb/cases/Incremental.class")


def spotbugs(jar: Path, classes: Path) -> set[tuple[str, str]]:
    """(bug type, method name) of every SpotBugs warning in Incremental."""
    with tempfile.NamedTemporaryFile(suffix=".xml", delete=False) as f:
        report = Path(f.name)
    subprocess.run(
        [
            "java",
            "-jar",
            str(jar),
            "-textui",
            "-quiet",
            "-effort:max",
            "-low",
            f"-xml:withMessages={report}",
            str(classes / CLASS),
        ],
        check=True,
        capture_output=True,
    )
    found = set()
    for bug in ET.parse(report).getroot().iter("BugInstance"):
        method = bug.find("Method")
        found.add((bug.get("type"), method.get("name") if method is not None else ""))
    report.unlink()
    return found


def introduced(path: Path) -> dict[str, dict[str, list[str]]]:
    """The errors each edit introduces, by method name (e.g. pageSizeRev0)."""
    base, out = None, {}
    for line in path.read_text().splitlines():
        r = json.loads(line)
        if "baseline" in r:
            base = r["baseline"]
        elif r.get("repetition") == 1 and "confirmed" in r:
            new = {}
            for key, errors in r["confirmed"].items():
                added = sorted(set(errors) - set(base.get(key, [])))
                if added:
                    new[key.split(".")[-1].split(":")[0] + "Rev0"] = added
            out[r["edit"]] = new
    return out


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--classes", type=Path, required=True)
    parser.add_argument("--spotbugs", type=Path, required=True)
    parser.add_argument("--results", type=Path, default=ROOT / "results/edits.jsonl")
    parser.add_argument("--jobs", type=int, default=4)
    args = parser.parse_args()

    raw = edits.load()
    original = (args.classes / CLASS).read_bytes()
    baseline = spotbugs(args.spotbugs, args.classes)
    bugs = introduced(args.results)

    def check(edit):
        with tempfile.TemporaryDirectory() as tmp:
            try:
                data = classfile.patch(original, edit, raw)
            except classfile.Unpatchable as e:
                return {"edit": edit.id, "skipped": str(e)}
            (Path(tmp) / CLASS).parent.mkdir(parents=True)
            (Path(tmp) / CLASS).write_bytes(data)
            warnings = sorted(spotbugs(args.spotbugs, Path(tmp)) - baseline)
        new_bugs = bugs.get(edit.id, {})
        return {
            "edit": edit.id,
            "change": edit.change,
            "introduced": new_bugs,
            "new_warnings": warnings,
            # a bug counts as found if SpotBugs newly warns in the method it is in
            "found": sorted(m for m in new_bugs if any(w[1] == m for w in warnings)),
        }

    with ThreadPoolExecutor(args.jobs) as pool:
        rows = list(pool.map(check, edits.all_edits(raw)))

    checked = [r for r in rows if "skipped" not in r]
    with_bugs = [r for r in checked if r["introduced"]]
    summary = {
        "tool": "SpotBugs 4.8.6, -effort:max -low",
        "baseline_warnings": sorted(baseline),
        "edits_checked": len(checked),
        "edits_skipped": [r for r in rows if "skipped" in r],
        "edits_introducing_bugs": len(with_bugs),
        "introduced_bugs": sum(len(r["introduced"]) for r in with_bugs),
        "introduced_bugs_found": sum(len(r["found"]) for r in with_bugs),
        "edits_with_new_warnings": sum(bool(r["new_warnings"]) for r in checked),
        "new_warning_types": Counter(w[0] for r in checked for w in r["new_warnings"]),
        "edits": rows,
    }
    out = args.results.parent / "spotbugs.json"
    out.write_text(json.dumps(summary, indent=2) + "\n")
    print(json.dumps({k: v for k, v in summary.items() if k != "edits"}, indent=2))


if __name__ == "__main__":
    main()
