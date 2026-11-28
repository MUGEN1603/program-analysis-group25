"""The program as the incremental analysis sees it: methods, edits and calls.

JPAMB has one version of each method, so revision k of method ``m`` is written as
the separate method ``mRevk``. This module reads the decompiled bytecode in
``target/decompiled`` and gives:

- ``logical_name``: the revision-independent name of a method (``Rev<k>`` removed),
  which the store uses as the key.
- ``code_hash``: a hash of a method's bytecode in which every invoked method is
  written by its logical name, so a caller whose own code is unchanged keeps its
  hash when its callees move to a new revision.
- ``Program``: one revision of the program, with its call graph, its strongly
  connected components (the cases in ``Calls.java`` are recursive) and the
  transitive callers of a method.
- ``diff``: which logical methods were added, removed or edited between two
  revisions.
"""

import hashlib
import json
import re
from collections import defaultdict, deque
from collections.abc import Iterable, Mapping
from dataclasses import dataclass, field
from pathlib import Path

from jpamb import jvm

# ``name`` + ``Rev`` + digits, directly before the ':' that starts the descriptor.
_REV_RE = re.compile(r"Rev(\d+)(?=:)")
_NAME_REV_RE = re.compile(r"Rev(\d+)$")


def canonical_json(obj) -> str:
    """The JSON text used for every hash, so equal values give equal hashes."""
    return json.dumps(obj, sort_keys=True, separators=(",", ":"), ensure_ascii=False)


def sha256(obj) -> str:
    return "sha256:" + hashlib.sha256(canonical_json(obj).encode("utf-8")).hexdigest()


def logical_name(method_id: str) -> str:
    """``jpamb.cases.Incremental.pageSizeRev1:(I)I`` -> ``jpamb.cases.Incremental.pageSize:(I)I``.

    Copies for the larger program keep their copy number (``mCopy3Rev1`` -> ``mCopy3``).
    """
    return _REV_RE.sub("", method_id, count=1)


def revision_of(method_id: str) -> int | None:
    """The k in ``mRevk``, or None for a method without revisions."""
    m = _REV_RE.search(method_id)
    return int(m.group(1)) if m else None


def _strip_rev(name: str) -> str:
    return _NAME_REV_RE.sub("", name)


def method_id_of(classname: jvm.ClassName, method_json: dict) -> str:
    """The JPAMB method id (``pkg.Class.name:(params)ret``) of a decompiled method."""
    params = jvm.ParameterType.from_json(method_json["params"], annotated=True)
    ret = method_json["returns"]["type"]
    mid = jvm.MethodID(
        name=method_json["name"],
        params=params,
        return_type=jvm.Type.from_json(ret) if ret is not None else None,
    )
    return jvm.AbsMethodID(classname, mid).encode()


def _invoked_id(op: dict) -> str | None:
    """The method id an ``invoke`` opcode calls, or None for invokedynamic."""
    if "ref" not in op["method"]:
        return None
    return jvm.Opcode.from_json(op).method.encode()


def normalise_code(code: dict) -> dict:
    """The parts of a method's code that decide its behaviour, independent of revisions.

    - ``offset`` is dropped and branch targets / exception ranges become op indices,
      so an edit only changes the ops it touches.
    - Invoked method names are replaced by their logical names.
    """
    ops = code["bytecode"]
    index_of = {op["offset"]: i for i, op in enumerate(ops)}

    def idx(offset):
        if offset in index_of:
            return index_of[offset]
        if not ops or offset > ops[-1]["offset"]:
            return len(ops)  # an exclusive end past the last op
        return ["offset", offset]  # not on an op boundary; keep it as is

    norm_ops = []
    for op in ops:
        op = {k: v for k, v in op.items() if k != "offset"}
        if "target" in op:
            op["target"] = idx(op["target"])
        if op["opr"] == "invoke":
            op["method"] = dict(op["method"], name=_strip_rev(op["method"]["name"]))
        norm_ops.append(op)

    exceptions = [
        {
            **e,
            "start": idx(e["start"]),
            "end": idx(e["end"]),
            "handler": idx(e["handler"]),
        }
        for e in code.get("exceptions") or []
    ]
    return {"bytecode": norm_ops, "exceptions": exceptions}


def code_hash(code: dict) -> str:
    return sha256(normalise_code(code))


@dataclass(frozen=True)
class MethodInfo:
    """One concrete method (one revision) found in the decompiled classes."""

    id: str  # e.g. jpamb.cases.Incremental.pageSizeRev0:(I)I
    logical: str  # e.g. jpamb.cases.Incremental.pageSize:(I)I
    revision: int | None
    code_hash: str
    calls: tuple[str, ...]  # concrete ids of statically invoked methods, in order


def read_methods(
    decompiled: Path, *, package: str = "jpamb/cases"
) -> dict[str, MethodInfo]:
    """Every method with code in the classes under ``decompiled/<package>``.

    Constructors and static initialisers are skipped: they are not benchmark
    methods and the analysis never starts from them.
    """
    methods: dict[str, MethodInfo] = {}
    root = Path(decompiled)
    for file in sorted((root / package).glob("**/*.json")):
        with open(file, encoding="utf-8") as fp:
            cls = json.load(fp)
        classname = jvm.ClassName.from_slashed(cls["name"])
        for m in cls["methods"]:
            if m["name"].startswith("<") or not m.get("code"):
                continue
            mid = method_id_of(classname, m)
            calls = tuple(
                callee
                for op in m["code"]["bytecode"]
                if op["opr"] == "invoke" and op["access"] == "static"
                if (callee := _invoked_id(op)) is not None
            )
            methods[mid] = MethodInfo(
                id=mid,
                logical=logical_name(mid),
                revision=revision_of(mid),
                code_hash=code_hash(m["code"]),
                calls=calls,
            )
    return methods


class StaleCallError(ValueError):
    """A method in revision k calls a different revision of a callee than revision k uses."""


@dataclass
class Program:
    """One revision of the program, keyed by logical name.

    ``methods[logical]`` is the concrete method used for that logical method, and
    ``callees[logical]`` the logical methods it calls (only methods in the program;
    library calls such as ``Math.abs`` are not part of the call graph).
    """

    methods: dict[str, MethodInfo]
    callees: dict[str, frozenset[str]]
    callers: dict[str, frozenset[str]] = field(init=False)

    def __post_init__(self):
        callers = defaultdict(set)
        for m, cs in self.callees.items():
            for c in cs:
                callers[c].add(m)
        self.callers = {m: frozenset(callers.get(m, ())) for m in self.methods}

    @classmethod
    def from_methods(
        cls,
        all_methods: Mapping[str, MethodInfo],
        revision: int | None = None,
        *,
        strict: bool = True,
    ) -> "Program":
        """The program at ``revision``.

        For each logical method, use its highest revision <= ``revision``
        (``None`` means the latest). Methods without ``Rev<k>`` are always included.

        With ``strict``, every call must go to the revision of the callee that this
        program uses. Otherwise the bytecode would run a different callee than the
        one the call graph and the stored summaries assume.
        """
        chosen: dict[str, MethodInfo] = {}
        for m in all_methods.values():
            if revision is not None and m.revision is not None and m.revision > revision:
                continue
            old = chosen.get(m.logical)
            if old is None or (m.revision or 0) > (old.revision or 0):
                chosen[m.logical] = m

        callees = {}
        for logical, m in chosen.items():
            cs = set()
            for callee_id in m.calls:
                callee = logical_name(callee_id)
                if callee not in chosen:
                    continue
                if strict and chosen[callee].id != callee_id:
                    raise StaleCallError(
                        f"{m.id} calls {callee_id}, but revision {revision} uses "
                        f"{chosen[callee].id}; add {logical}Rev{revision} or fix the call"
                    )
                cs.add(callee)
            callees[logical] = frozenset(cs)
        return cls(chosen, callees)

    @classmethod
    def load(
        cls,
        decompiled: Path,
        revision: int | None = None,
        *,
        package: str = "jpamb/cases",
        strict: bool = True,
    ) -> "Program":
        return cls.from_methods(
            read_methods(decompiled, package=package), revision, strict=strict
        )

    def restrict(self, logicals: Iterable[str]) -> "Program":
        """The sub-program of ``logicals`` and everything they call."""
        keep: set[str] = set()
        todo = deque(logicals)
        while todo:
            m = todo.popleft()
            if m in keep or m not in self.methods:
                continue
            keep.add(m)
            todo.extend(self.callees[m])
        return Program(
            {m: self.methods[m] for m in keep}, {m: self.callees[m] for m in keep}
        )

    def transitive_callers(self, logicals: Iterable[str]) -> set[str]:
        """Every method that can reach one of ``logicals`` through calls (excluding
        ``logicals`` themselves unless they are on a cycle back to themselves)."""
        seen: set[str] = set()
        todo = deque(c for m in logicals for c in self.callers.get(m, ()))
        while todo:
            m = todo.popleft()
            if m in seen:
                continue
            seen.add(m)
            todo.extend(self.callers.get(m, ()))
        return seen

    def sccs(self) -> list[list[str]]:
        """Strongly connected components, callees before callers (bottom-up order).

        A summary of a method needs the summaries of its callees, so analysing the
        components in this order sees each callee before its callers; methods in one
        component (recursion) have to be analysed together to a fixpoint.
        Iterative Tarjan, so deep call chains don't hit Python's recursion limit.
        """
        index: dict[str, int] = {}
        low: dict[str, int] = {}
        on_stack: set[str] = set()
        stack: list[str] = []
        out: list[list[str]] = []
        counter = 0

        for root in sorted(self.methods):
            if root in index:
                continue
            work = [(root, iter(sorted(self.callees[root])))]
            index[root] = low[root] = counter
            counter += 1
            stack.append(root)
            on_stack.add(root)
            while work:
                v, it = work[-1]
                for w in it:
                    if w not in index:
                        index[w] = low[w] = counter
                        counter += 1
                        stack.append(w)
                        on_stack.add(w)
                        work.append((w, iter(sorted(self.callees[w]))))
                        break
                    if w in on_stack:
                        low[v] = min(low[v], index[w])
                else:
                    work.pop()
                    if work:
                        u = work[-1][0]
                        low[u] = min(low[u], low[v])
                    if low[v] == index[v]:
                        comp = []
                        while True:
                            w = stack.pop()
                            on_stack.discard(w)
                            comp.append(w)
                            if w == v:
                                break
                        out.append(sorted(comp))
        return out

    def is_recursive(self, logical: str) -> bool:
        return logical in self.transitive_callers([logical])

    def to_json(self) -> dict:
        """The ``callgraph.json`` content of the store."""
        return {
            m: {
                "revision": info.id,
                "code_hash": info.code_hash,
                "callees": sorted(self.callees[m]),
            }
            for m, info in sorted(self.methods.items())
        }


@dataclass(frozen=True)
class Diff:
    added: frozenset[str]
    removed: frozenset[str]
    edited: frozenset[str]

    @property
    def changed(self) -> frozenset[str]:
        return self.added | self.removed | self.edited

    def __bool__(self):
        return bool(self.changed)


def diff(old: Mapping[str, str], new: Mapping[str, str]) -> Diff:
    """Compare two ``logical name -> code hash`` maps.

    Use ``hashes(program)`` or the ``code_hash`` fields of a stored call graph.
    """
    return Diff(
        added=frozenset(new.keys() - old.keys()),
        removed=frozenset(old.keys() - new.keys()),
        edited=frozenset(m for m in old.keys() & new.keys() if old[m] != new[m]),
    )


def hashes(program: Program) -> dict[str, str]:
    return {m: info.code_hash for m, info in program.methods.items()}
