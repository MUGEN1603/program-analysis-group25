"""The larger program of the evaluation: copies of the 20 team methods.

Copy k of ``mRev0`` is ``mCopy<k>Rev0``. It calls copy k of each callee and
adds k to every integer constant of at least 2, so the copies compute other
values than the originals. The originals are unchanged, so the edits of
``edits.py`` apply to the larger program at the same instructions.
"""

import copy

import edits


def _rename(name: str, k: int) -> str:
    return name.removesuffix("Rev0") + f"Copy{k}Rev0"


def build(raw: dict, copies: int) -> dict:
    """``raw`` with ``copies`` extra copies of every team method."""
    team = set(edits.team_methods(raw))
    out = copy.deepcopy(raw)
    for k in range(1, copies + 1):
        for method in raw["methods"]:
            if method["name"] not in team:
                continue
            m = copy.deepcopy(method)
            m["name"] = _rename(m["name"], k)
            for op in m["code"]["bytecode"]:
                c = edits._int(op)
                if c is not None and c >= 2:
                    op["value"]["value"] = c + k
                target = op.get("method", {})
                if op["opr"] == "invoke" and target.get("name") in team:
                    target["name"] = _rename(target["name"], k)
            out["methods"].append(m)
    return out
