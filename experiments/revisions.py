"""Write the 100 edits into Incremental.java, numbered per method."""

import json
import re
import subprocess
import sys
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass
from pathlib import Path
from tempfile import TemporaryDirectory

ROOT = Path(__file__).resolve().parents[1]
SOURCE = ROOT / "cases/jpamb/cases/Incremental.java"
EDITS = ROOT / "experiments/edits.json"
BUILD = ROOT / "build"
MARKER = "  // Revisions written by experiments/revisions.py\n"
PER_METHOD = 5
TOTAL = 100
TIMEOUT = 5

METHOD = re.compile(
    r"(?:  //[^\n]*\n)?"
    r"((?:  @Case\(\"[^\"]*\"\)\n)+)"
    r"(  @Tag\(\{[^}]*\}\)\n)"
    r"  public static (\S+) (\w+)Rev0\(([^)]*)\) \{\n"
    r"(.*?\n)  \}\n",
    re.DOTALL,
)
DESCRIPTOR = {"int": "I", "boolean": "Z", "int[]": "[I", "void": "V"}
SHIFT = {"<=": ("<", 1), "<": ("<=", -1), ">=": (">", -1), ">": (">=", 1)}
NEGATE = {"==": "!=", "!=": "==", "<": ">=", ">=": "<", "<=": ">", ">": "<="}
LOOSEN = {"<": "<=", "<=": "<", ">": ">=", ">=": ">", "==": "<=", "!=": ">"}
OPERATOR = {"+": "-*", "-": "+*", "*": "/+", "/": "*%", "%": "/*"}


@dataclass(frozen=True)
class Method:
    name: str
    returns: str
    params: str
    tag: str
    body: str
    cases: tuple[tuple[str, str], ...]

    def id(self, name: str) -> str:
        args = "".join(DESCRIPTOR[p.split()[0]] for p in self.params.split(", ") if p)
        return f"jpamb.cases.Incremental.{name}:({args}){DESCRIPTOR[self.returns]}"

    def java(self, name: str, body: str, cases) -> str:
        lines = "".join(f'  @Case("{i} -> {o}")\n' for i, o in cases)
        head = f"  public static {self.returns} {name}({self.params})"
        return f"{lines}{self.tag}{head} {{\n{body}  }}\n"


@dataclass(frozen=True)
class Edit:
    method: str
    start: int
    end: int
    text: str
    kind: str
    change: str

    def apply(self, body: str) -> str:
        return body[: self.start] + self.text + body[self.end :]


def parse(source: str) -> tuple[str, dict[str, Method]]:
    if MARKER in source:
        rev0 = source.split(MARKER)[0].rstrip() + "\n"
    else:
        rev0 = source.rstrip().removesuffix("}").rstrip() + "\n"
    methods = {}
    for cases, tag, returns, name, params, body in METHOD.findall(rev0):
        pairs = tuple(
            tuple(c.split(" -> ")) for c in re.findall(r'@Case\("([^"]*)"\)', cases)
        )
        methods[name] = Method(name, returns, params, tag, body, pairs)
    return rev0, methods


def callers(methods: dict[str, Method], name: str) -> list[str]:
    found, todo = {name}, [name]
    while todo:
        callee = todo.pop()
        for m in methods.values():
            if m.name not in found and f"{callee}Rev0(" in m.body:
                found.add(m.name)
                todo.append(m.name)
    return [m for m in methods if m in found]


def candidates(m: Method) -> list[Edit]:
    refactor, places = [], {}

    def add(match, group, text, change):
        places.setdefault(match.start(group), []).append(
            Edit(m.name, match.start(group), match.end(group), text, "values", change)
        )

    for match in re.finditer(r"(<=|>=|<|>) (\d+)\b", m.body):
        op, c = match[1], int(match[2])
        new, delta = SHIFT[op]
        text = f"{new} {c + delta}"
        refactor.append(
            Edit(
                m.name,
                match.start(),
                match.end(),
                text,
                "refactor",
                f"{match[0]} to {text}",
            )
        )
    for match in re.finditer(r"% (\d+) (?===|!=)", m.body):
        refactor.append(
            Edit(
                m.name,
                match.start(1),
                match.end(1),
                f"-{match[1]}",
                "refactor",
                f"% {match[1]} to % -{match[1]}",
            )
        )
    for match in re.finditer(r"(?<![\w.])(\d+)\b", m.body):
        c = int(match[1])
        values = []
        for v in [c + 1, c - 1, 0, -c] if c else [1, -1, 2]:
            if v not in values:
                values.append(v)
                add(match, 1, str(v), f"{c} to {v}")
    for match in re.finditer(r" (<=|>=|==|!=|<|>) ", m.body):
        add(match, 1, NEGATE[match[1]], f"{match[1]} to {NEGATE[match[1]]}")
        add(match, 1, LOOSEN[match[1]], f"{match[1]} to {LOOSEN[match[1]]}")
    for match in re.finditer(r" ([-+*/%]) ", m.body):
        for op in OPERATOR[match[1]]:
            add(match, 1, op, f"{match[1]} to {op}")
    rounds = [places[k] for k in sorted(places)]
    spread = []
    while any(rounds):
        for r in rounds:
            if r:
                spread.append(r.pop(0))
    return refactor + spread


def revised(method: str, edited: str, j: int) -> str:
    if method == edited:
        return f"{method}Rev{j}"
    return f"{method}_{edited}Rev{j}"


def revision(methods: dict[str, Method], edit: Edit, j: int, cases=None) -> str:
    affected = callers(methods, edit.method)
    out = []
    for name in affected:
        m = methods[name]
        body = edit.apply(m.body) if name == edit.method else m.body
        for other in affected:
            body = body.replace(f"{other}Rev0(", f"{revised(other, edit.method, j)}(")
        new_cases = cases[name] if cases else m.cases
        out.append(m.java(revised(name, edit.method, j), body, new_cases))
    return "\n".join(out)


def javac(target: Path, source: Path, classpath: Path) -> bool:
    command = [
        "javac",
        "-nowarn",
        "-d",
        str(target),
        "-cp",
        str(classpath),
        str(source),
    ]
    return subprocess.run(command, capture_output=True, check=False).returncode == 0


def outcome(classpath: str, methodid: str, argument: str) -> str | None:
    try:
        run = subprocess.run(
            ["java", "-cp", classpath, "-ea", "jpamb.Runtime", methodid, argument],
            capture_output=True,
            text=True,
            timeout=TIMEOUT,
            check=False,
        )
    except subprocess.TimeoutExpired:
        return "*"
    return run.stdout.strip() if run.returncode == 0 else None


def check(rev0: str, methods: dict[str, Method], base: Path, edit: Edit):
    with TemporaryDirectory(dir=BUILD) as tmp:
        source = Path(tmp) / "jpamb/cases/Incremental.java"
        source.parent.mkdir(parents=True)
        source.write_text(rev0 + "\n" + revision(methods, edit, 1) + "}\n")
        classes = Path(tmp) / "classes"
        classes.mkdir()
        if not javac(classes, source, base):
            return None
        cases = {}
        for name in callers(methods, edit.method):
            m = methods[name]
            methodid = m.id(revised(name, edit.method, 1))
            results = [outcome(f"{classes}:{base}", methodid, i) for i, _ in m.cases]
            if None in results:
                return None
            cases[name] = tuple((i, o) for (i, _), o in zip(m.cases, results))
        return cases


def valid(rev0: str, methods: dict[str, Method], base: Path, m: Method):
    out = []
    for edit in candidates(m)[: 3 * PER_METHOD]:
        cases = check(rev0, methods, base, edit)
        if cases is not None:
            out.append((edit, cases))
    return out


def choose(rev0: str, methods: dict[str, Method], base: Path):
    with ThreadPoolExecutor() as pool:
        jobs = [pool.submit(valid, rev0, methods, base, m) for m in methods.values()]
        pools = {name: job.result() for name, job in zip(methods, jobs)}
    chosen = {n: pool[:PER_METHOD] for n, pool in pools.items()}
    missing = TOTAL - sum(map(len, chosen.values()))
    while missing > 0:
        grew = False
        for n, pool in pools.items():
            if missing and len(pool) > len(chosen[n]):
                chosen[n].append(pool[len(chosen[n])])
                missing -= 1
                grew = True
        if not grew:
            raise ValueError(f"only {TOTAL - missing} valid edits")
    return [pair for pairs in chosen.values() for pair in pairs]


def agrees(line: str) -> bool:
    methodid, case = line.split(None, 1)
    argument, expected = case.strip().split(" -> ")
    return outcome(str(ROOT / "target/classes"), methodid, argument) == expected


def verify() -> int:
    lines = [
        line
        for line in (ROOT / "target/stats/cases.txt").read_text().splitlines()
        if ".Incremental." in line
    ]
    with ThreadPoolExecutor() as pool:
        results = list(pool.map(agrees, lines))
    failed = 0
    for line, ok in zip(lines, results):
        if not ok:
            print("wrong:", line)
            failed += 1
    print(f"{len(lines) - failed} of {len(lines)} cases agree with the JVM")
    return int(failed > 0)


def main():
    rev0, methods = parse(SOURCE.read_text())
    BUILD.mkdir(exist_ok=True)
    with TemporaryDirectory(dir=BUILD) as tmp:
        clean = Path(tmp) / "jpamb/cases/Incremental.java"
        clean.parent.mkdir(parents=True)
        clean.write_text(rev0 + "}\n")
        base = ROOT / "target/classes"
        (Path(tmp) / "rev0").mkdir()
        if not javac(Path(tmp) / "rev0", clean, base):
            raise SystemExit("javac failed on the Rev0 methods")
        edits = choose(rev0, methods, base)

        parts, rows, counts = [rev0, "\n", MARKER], [], {}
        for edit, cases in edits:
            j = counts.get(edit.method, 0) + 1
            counts[edit.method] = j
            affected = callers(methods, edit.method)
            rows.append(
                {
                    "id": f"{edit.method}-{j}",
                    "method": edit.method,
                    "revision": j,
                    "kind": edit.kind,
                    "change": edit.change,
                    "callers": [c for c in affected if c != edit.method],
                }
            )
            parts.append(f"\n  // {edit.method}Rev{j}: {edit.change}\n")
            parts.append(revision(methods, edit, j, cases))
        parts.append("}\n")
        SOURCE.write_text("".join(parts))
        check_classes = Path(tmp) / "final"
        check_classes.mkdir()
        if not javac(check_classes, SOURCE, base):
            raise SystemExit("javac failed on the generated revisions")
    EDITS.write_text(json.dumps(rows, indent=2) + "\n")
    kinds = [r["kind"] for r in rows]
    print(f"{len(rows)} revisions, {kinds.count('refactor')} refactorings -> {SOURCE}")


if __name__ == "__main__":
    if "--check" in sys.argv:
        sys.exit(verify())
    main()
