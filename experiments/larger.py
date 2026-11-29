"""The larger program of the evaluation: unedited copies of the 20 methods.

Copy c of ``mRev0`` is ``mCopy<c>Rev0``. It calls copy c of each callee and
adds c to every integer constant of at least 2, so the copies compute other
values than the originals. An edit changes the original only.
"""

import copy


def _rename(name: str, c: int) -> str:
    return name.removesuffix("Rev0") + f"Copy{c}Rev0"


def build(raw: dict, rev0: list[dict], copies: int) -> dict:
    """``raw`` with ``copies`` extra copies of every method in ``rev0``."""
    names = {m["name"] for m in rev0}
    out = copy.deepcopy(raw)
    for c in range(1, copies + 1):
        for method in rev0:
            m = copy.deepcopy(method)
            m["name"] = _rename(m["name"], c)
            for op in m["code"]["bytecode"]:
                value = op.get("value")
                if (
                    op["opr"] == "push"
                    and value
                    and value["type"] == "integer"
                    and value["value"] >= 2
                ):
                    value["value"] += c
                target = op.get("method", {})
                if op["opr"] == "invoke" and target.get("name") in names:
                    target["name"] = _rename(target["name"], c)
            out["methods"].append(m)
    return out
