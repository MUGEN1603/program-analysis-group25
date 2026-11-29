"""Check which introduced bugs SpotBugs and Infer report.

``results/edits.jsonl`` tells us which errors an edit introduced: the errors
the fuzzer confirms after the edit but not before. A tool finds such a bug if
it warns in the revised method about something it does not warn about in
``mRev0``. A tool that is not installed is skipped.
"""

import argparse
import json
import re
import shutil
import subprocess
import xml.etree.ElementTree as ET
from collections import Counter
from pathlib import Path
from tempfile import TemporaryDirectory

ROOT = Path(__file__).resolve().parents[1]
CLASSES = ROOT / "target/classes"
SOURCE = ROOT / "cases/jpamb/cases/Incremental.java"
NAME = re.compile(r"(?:([A-Za-z]+)_)?([A-Za-z]+)Rev(\d+)$")


def split(folder: Path) -> list[Path]:
    head, body = SOURCE.read_text().split("public class Incremental {\n", 1)
    parts = re.split(r"\n  // \w+Rev\d+: [^\n]*\n", body.rstrip().removesuffix("}"))
    rev0 = parts[0].split("  // Revisions written by")[0].rstrip()
    files = []
    for k, methods in enumerate(parts):
        file = folder / f"jpamb/cases/Incremental{k}.java"
        file.parent.mkdir(parents=True, exist_ok=True)
        extra = "" if k == 0 else "\n\n" + methods.rstrip()
        file.write_text(f"{head}public class Incremental{k} {{\n{rev0}{extra}\n}}\n")
        files.append(file)
    return files


def javac(folder: Path) -> list[str]:
    sources = [str(f) for f in split(folder / "src")]
    return [
        "javac",
        "--release",
        "21",
        "-g",
        "-nowarn",
        "-d",
        str(folder / "classes"),
        "-cp",
        str(CLASSES),
        *sources,
    ]


def spotbugs(jar: Path) -> set[tuple[str, str]]:
    """(bug type, method name) of every SpotBugs warning in the revisions."""
    with TemporaryDirectory() as tmp:
        subprocess.run(javac(Path(tmp)), check=True, capture_output=True)
        report = Path(tmp) / "spotbugs.xml"
        subprocess.run(
            [
                "java",
                "-jar",
                str(jar),
                "-textui",
                "-quiet",
                "-effort:max",
                "-low",
                "-auxclasspath",
                str(CLASSES),
                f"-xml:withMessages={report}",
                str(Path(tmp) / "classes"),
            ],
            check=True,
            capture_output=True,
        )
        found = set()
        for bug in ET.parse(report).getroot().iter("BugInstance"):
            method = bug.find("Method")
            found.add(
                (bug.get("type"), method.get("name") if method is not None else "")
            )
        return found


def infer(binary: str) -> set[tuple[str, str]]:
    with TemporaryDirectory() as tmp:
        subprocess.run(
            [binary, "run", "-o", f"{tmp}/out", "--", *javac(Path(tmp))],
            check=True,
            capture_output=True,
        )
        issues = json.loads(Path(tmp, "out/report.json").read_text())
    found = set()
    for issue in issues:
        method = re.search(r"(\w+)\(", issue["procedure"])
        found.add((issue["bug_type"], method[1] if method else ""))
    return found


def introduced(path: Path) -> dict[tuple[str, int], dict[str, list[str]]]:
    """The errors each edit introduces, by method name without its suffix."""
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
                    new[key.split(".")[-1].split(":")[0]] = added
            out[(r["method"], r["revision"])] = new
    return out


def compare(tool: str, warnings: set[tuple[str, str]], bugs) -> dict:
    baseline, by_edit = set(), {}
    for kind, name in warnings:
        match = NAME.match(name)
        if not match:
            continue
        caller, edited, j = match[1], match[2], int(match[3])
        if j == 0:
            baseline.add((kind, edited))
        else:
            by_edit.setdefault((edited, j), set()).add((kind, caller or edited))
    rows = []
    for (method, j), new_bugs in sorted(bugs.items()):
        new = sorted(by_edit.get((method, j), set()) - baseline)
        rows.append(
            {
                "edit": f"{method}-{j}",
                "introduced": new_bugs,
                "new_warnings": new,
                "found": sorted(m for m in new_bugs if any(w[1] == m for w in new)),
            }
        )
    with_bugs = [r for r in rows if r["introduced"]]
    return {
        "tool": tool,
        "baseline_warnings": sorted(baseline),
        "edits_checked": len(rows),
        "edits_introducing_bugs": len(with_bugs),
        "introduced_bugs": sum(len(r["introduced"]) for r in with_bugs),
        "introduced_bugs_found": sum(len(r["found"]) for r in with_bugs),
        "edits_with_new_warnings": sum(bool(r["new_warnings"]) for r in rows),
        "new_warning_types": Counter(w[0] for r in rows for w in r["new_warnings"]),
        "edits": rows,
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--spotbugs", type=Path, help="path to spotbugs.jar")
    parser.add_argument("--infer", default="infer", help="the infer executable")
    parser.add_argument("--results", type=Path, default=ROOT / "results/edits.jsonl")
    args = parser.parse_args()

    bugs = introduced(args.results)
    out = {}
    if args.spotbugs and args.spotbugs.is_file():
        out["spotbugs"] = compare(
            "SpotBugs, -effort:max -low", spotbugs(args.spotbugs), bugs
        )
    else:
        out["spotbugs"] = {"skipped": "no spotbugs.jar given with --spotbugs"}
    if binary := shutil.which(args.infer):
        out["infer"] = compare("Infer", infer(binary), bugs)
    else:
        out["infer"] = {"skipped": f"{args.infer} not found"}
    (args.results.parent / "tools.json").write_text(json.dumps(out, indent=2) + "\n")
    for name, result in out.items():
        print(name, json.dumps({k: v for k, v in result.items() if k != "edits"}))


if __name__ == "__main__":
    main()
