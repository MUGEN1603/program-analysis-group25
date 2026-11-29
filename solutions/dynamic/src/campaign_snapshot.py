"""Caller invalidation and execution views for complete JVM2JSON snapshots."""

import hashlib
import json
from collections import defaultdict, deque
from dataclasses import dataclass
from pathlib import Path

from array_values import ARRAY_OPS
from scalar_execution import ScalarBytecode

import jpamb
import jvm
from jpamb.revision import load_method_view, static_call_graph


def affected_methods(changed, *graphs) -> set[str]:
    callers = defaultdict(set)
    for graph in graphs:
        for caller, targets in graph.items():
            for callee in targets:
                callers[callee].add(caller)
    affected = set(changed)
    pending = deque(affected)
    while pending:
        unseen = callers[pending.popleft()] - affected
        pending.extend(unseen)
        affected.update(unseen)
    return affected


def components(graph, roots) -> list[list[str]]:
    index, low, stack, out = {}, {}, [], []

    def visit(v):
        index[v] = low[v] = len(index)
        stack.append(v)
        for w in graph.get(v, ()):
            if w not in index:
                visit(w)
                low[v] = min(low[v], low[w])
            elif w in stack:
                low[v] = min(low[v], index[w])
        if low[v] == index[v]:
            component = []
            while not component or component[-1] != v:
                component.append(stack.pop())
            out.append(sorted(component))

    for root in sorted(roots):
        if root not in index:
            visit(root)
    return out


class _DecodedSuite(jpamb.Suite):
    """Read from the same in-memory class files used to construct the diff."""

    def __init__(self, folder, classes):
        super().__init__(folder)
        self.classes_by_name = classes

    def findclass(self, cn, *, eff):
        try:
            return self.classes_by_name[cn.slashed()]
        except KeyError as exc:
            raise FileNotFoundError(cn.slashed()) from exc


def _assertion_initializer(owner):
    # javac's -ea flag initializer. Any other initialization needs a JVM model.
    return [
        {
            "opr": "push",
            "value": {"type": "class", "value": {"kind": "class", "name": owner}},
        },
        {
            "opr": "invoke",
            "access": "virtual",
            "method": {
                "name": "desiredAssertionStatus",
                "args": [],
                "ref": {"kind": "class", "name": "java/lang/Class"},
                "returns": "boolean",
            },
        },
        {"opr": "ifz", "condition": "ne", "target": 5},
        {"opr": "push", "value": {"type": "integer", "value": 1}},
        {"opr": "goto", "target": 6},
        {"opr": "push", "value": {"type": "integer", "value": 0}},
        {
            "opr": "put",
            "static": True,
            "field": {"class": owner, "name": "$assertionsDisabled", "type": "boolean"},
        },
        {"opr": "return", "type": None},
    ]


def _class_scope(raw):
    if (raw.get("super") or {}).get("name") != "java/lang/Object" or raw.get(
        "interfaces"
    ):
        return "unsupported class hierarchy"
    initializer = next((m for m in raw["methods"] if m["name"] == "<clinit>"), None)
    if initializer:
        fields = [
            f for f in raw.get("fields", []) if f["name"] == "$assertionsDisabled"
        ]
        if (
            len(fields) != 1
            or set(fields[0]["access"]) != {"static", "final", "synthetic"}
            or fields[0]["type"].get("base") != "boolean"
            or fields[0]["value"] is not None
        ):
            return "unsupported class initialization"
        code = initializer["code"]
        ops = [
            {k: v for k, v in op.items() if k != "offset"} for op in code["bytecode"]
        ]
        if code["exceptions"] or ops != _assertion_initializer(raw["name"]):
            return "unsupported class initialization"
    return None


def _method_scope(method, owner, has_assertion_flag):
    if "static" not in method["access"] or "synchronized" in method["access"]:
        return "unsupported method access"
    code = method["code"]
    if not code or code["exceptions"]:
        return "missing bytecode or exception handlers"
    for op in code["bytecode"]:
        kind = op["opr"]
        if kind == "invoke":
            if op["access"] == "static":
                continue
            if (
                op["access"] == "special"
                and jvm.AbsMethodID.from_json(op["method"]).encode()
                == "java.lang.AssertionError.<init>:()V"
            ):
                continue
            return "unsupported dispatch"
        if (
            kind == "get"
            and op.get("static")
            and has_assertion_flag
            and op["field"]
            == {
                "name": "$assertionsDisabled",
                "type": "boolean",
                "class": owner,
            }
        ):
            continue
        if kind == "new" and op["class"] == "java/lang/AssertionError":
            continue
        if kind in ARRAY_OPS:
            continue
        if kind in {"if", "ifz"}:
            if op.get("condition") not in {
                "eq",
                "ne",
                "lt",
                "le",
                "gt",
                "ge",
                "is",
                "isnot",
            }:
                return f"unsupported condition {op.get('condition')}"
            continue
        if kind not in {
            "push",
            "load",
            "store",
            "incr",
            "binary",
            "goto",
            "return",
            "throw",
            "dup",
        }:
            return f"unsupported instruction {kind}"
    return None


@dataclass
class Snapshot:
    methods: dict
    physical: dict[str, str]
    logical: dict[str, str]
    graph: dict[str, list[str]]
    unsupported: dict[str, str]
    bytecode: ScalarBytecode
    heap_methods: set[str]
    revision_number: int | None

    @property
    def identity(self):
        return self.bytecode.revision

    @classmethod
    def load(cls, folder: Path, revision: int | None = None):
        view = load_method_view(folder, revision)
        missing = view.versioned - view.methods.keys()
        if missing:
            raise ValueError(
                f"Incomplete Rev{revision} view; materialize carry-forward or use separate complete folders: {sorted(missing)}"
            )
        graph = static_call_graph(view.methods)
        heap_methods = {
            key
            for key, method in view.methods.items()
            if "[" in key.split(":", 1)[1]
            or any(
                op["opr"] in ARRAY_OPS
                for op in (method["code"] or {}).get("bytecode", [])
            )
        }
        reasons = {}
        class_scope = {name: _class_scope(raw) for name, raw in view.classes.items()}
        assertion_owners = {
            name
            for name, raw in view.classes.items()
            if any(m["name"] == "<clinit>" for m in raw["methods"])
        }
        for key, method in view.methods.items():
            owner = jvm.AbsMethodID.decode(key).classname.slashed()
            reason = class_scope[owner] or _method_scope(
                method, owner, owner in assertion_owners
            )
            if not reason and any(target not in view.methods for target in graph[key]):
                reason = "unknown external static target"
            if reason:
                reasons[key] = reason
        for key in affected_methods(reasons, graph) - reasons.keys():
            reasons[key] = "depends on an unsupported method"
        identity = hashlib.sha256(
            json.dumps(
                [revision, view.classes], sort_keys=True, separators=(",", ":")
            ).encode()
        ).hexdigest()
        bc = ScalarBytecode(
            _DecodedSuite(folder.resolve(), view.classes),
            jpamb.Effect(None),
            revision=identity,
        )
        return cls(
            view.methods,
            view.physical,
            {v: k for k, v in view.physical.items()},
            graph,
            reasons,
            bc,
            affected_methods(heap_methods, graph),
            revision,
        )
