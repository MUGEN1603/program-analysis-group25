"""The 100 edits of the evaluation, applied to the decoded bytecode of Incremental.

Every edit changes one instruction (or one push and the comparison after it) in
one of the 20 team methods and keeps the method names, so the edited class is
compared with the original at revision 0, like the pagination demo in
``campaign_experiment``.

An edit has one of three kinds, matching the edit rules of the proposal:

* ``refactor``: the method does the same thing, e.g. ``x <= 50`` becomes ``x < 51``;
* ``values``: the method computes other values (a constant, operator or
  comparison changes). Whether the summary also changes is decided afterwards
  from the static analysis, which splits these into the second and third rule.
"""

import copy
import json
from dataclasses import asdict, dataclass
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
CLASS = ROOT / "target/decompiled/jpamb/cases/Incremental.json"
PER_METHOD = 5
TOTAL = 100

# x <= c is x < c + 1, and so on.
SHIFT = {"le": ("lt", 1), "lt": ("le", -1), "ge": ("gt", -1), "gt": ("ge", 1)}
NEGATE = {"eq": "ne", "ne": "eq", "lt": "ge", "ge": "lt", "le": "gt", "gt": "le"}
# x < y becomes x <= y and so on: same comparison, one value moves to the other side.
LOOSEN = {"lt": "le", "le": "lt", "gt": "ge", "ge": "gt", "eq": "le", "ne": "gt"}
OPERATOR = {
    "add": ["sub", "mul"],
    "sub": ["add", "mul"],
    "mul": ["div", "add"],
    "div": ["mul", "rem"],
    "rem": ["div", "mul"],
}


@dataclass(frozen=True)
class Edit:
    id: str
    method: str  # physical name, e.g. pageSizeRev0
    index: int  # first changed instruction
    kind: str  # refactor or values
    change: str  # readable description

    def apply(self, raw: dict) -> dict:
        new = copy.deepcopy(raw)
        ops = _ops(new, self.method)
        _CHANGES[self.change.split(" ", 1)[0]](ops, self.index, self.change)
        return new


def _ops(raw, name):
    return next(m for m in raw["methods"] if m["name"] == name)["code"]["bytecode"]


def _int(op):
    v = op.get("value")
    return v["value"] if op["opr"] == "push" and v and v["type"] == "integer" else None


def _shift(ops, i, change):
    cond, delta = SHIFT[ops[i + 1]["condition"]]
    ops[i]["value"]["value"] += delta
    ops[i + 1]["condition"] = cond


def _const(ops, i, change):
    ops[i]["value"]["value"] = int(change.rsplit(" ", 1)[1])


def _negate(ops, i, change):
    ops[i]["condition"] = NEGATE[ops[i]["condition"]]


def _loosen(ops, i, change):
    ops[i]["condition"] = LOOSEN[ops[i]["condition"]]


def _sign(ops, i, change):
    ops[i]["value"]["value"] = -ops[i]["value"]["value"]


def _operator(ops, i, change):
    ops[i]["operant"] = change.rsplit(" ", 1)[1]


_CHANGES = {
    "shift": _shift,
    "const": _const,
    "negate": _negate,
    "loosen": _loosen,
    "sign": _sign,
    "operator": _operator,
}


def candidates(name: str, ops: list) -> list[Edit]:
    """Every edit of one method, refactorings first, then one per instruction in
    turn so that the chosen edits spread over the method."""
    refactor, rounds = [], []
    for i, op in enumerate(ops):
        c = _int(op)
        nxt = ops[i + 1] if i + 1 < len(ops) else {}
        if c is not None and nxt.get("opr") == "if" and nxt["condition"] in SHIFT:
            cond, delta = SHIFT[nxt["condition"]]
            refactor.append(
                Edit(
                    "",
                    name,
                    i,
                    "refactor",
                    f"shift x {nxt['condition']} {c} to x {cond} {c + delta}",
                )
            )
        after = ops[i + 2] if i + 2 < len(ops) else {}
        if (
            c
            and nxt.get("opr") == "binary"
            and nxt["operant"] == "rem"
            and after.get("opr") == "ifz"
            and after["condition"] in ("eq", "ne")
        ):
            # x % c is zero exactly when x % -c is.
            refactor.append(Edit("", name, i, "refactor", f"sign x % {c} to x % {-c}"))
        here = []
        if c is not None:
            for v in dict.fromkeys([c + 1, c - 1, 0 if c else 2, -c if c else -1]):
                if v != c:
                    here.append(Edit("", name, i, "values", f"const {c} to {v}"))
        if op["opr"] in ("if", "ifz"):
            cond = op["condition"]
            here.append(Edit("", name, i, "values", f"negate {cond} to {NEGATE[cond]}"))
            here.append(Edit("", name, i, "values", f"loosen {cond} to {LOOSEN[cond]}"))
        if op["opr"] == "binary" and op["operant"] in OPERATOR:
            for o in OPERATOR[op["operant"]]:
                here.append(
                    Edit("", name, i, "values", f"operator {op['operant']} to {o}")
                )
        if here:
            rounds.append(here)
    spread = []
    while any(rounds):
        for r in rounds:
            if r:
                spread.append(r.pop(0))
    return refactor + spread


def team_methods(raw: dict) -> list[str]:
    return [m["name"] for m in raw["methods"] if m["name"].endswith("Rev0")]


def all_edits(raw: dict) -> list[Edit]:
    """PER_METHOD edits per method; methods with fewer candidates leave their
    share to the methods with more, in order, until there are TOTAL."""
    pools = {n: candidates(n, _ops(raw, n)) for n in team_methods(raw)}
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
            raise ValueError(f"only {TOTAL - missing} edits available")
    edits = []
    for n, es in chosen.items():
        for k, e in enumerate(es, 1):
            edits.append(
                Edit(
                    f"{n.removesuffix('Rev0')}-{k}", e.method, e.index, e.kind, e.change
                )
            )
    return edits


def load() -> dict:
    return json.loads(CLASS.read_text())


if __name__ == "__main__":
    edits = all_edits(load())
    print(json.dumps([asdict(e) for e in edits], indent=2))
    print(
        len(edits), "edits,", sum(e.kind == "refactor" for e in edits), "refactorings"
    )
