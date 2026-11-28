"""Re-running the hybrid analysis after an edit, reusing the saved results.

Two approaches live here:

- ``full``: analyse and fuzz every method from scratch (the RQ1 reference).
- ``call-graph``: the baseline. Re-analyse and re-fuzz the edited methods and every
  method that can reach them through calls; keep every other saved result.

Behaviour-based invalidation (the contribution) plugs into the same ``run`` with
its own choice of what to redo.

The analysis and the fuzzer are passed in as a ``Backend``, so this module does
not depend on how either of them works.
"""

import hashlib
import time
from collections import defaultdict
from collections.abc import Callable, Iterable
from dataclasses import dataclass, field
from typing import Protocol

from program import Diff, Program, diff, hashes
from store import Store, make_record, needs_fuzzing

SummaryOf = Callable[[str], dict | None]


class Backend(Protocol):
    def summarise(
        self, program: Program, component: list[str], summary_of: SummaryOf
    ) -> dict[str, dict]:
        """Summaries for every method in ``component`` (one SCC of the call graph).

        The methods of a component call each other, so they are summarised
        together. ``summary_of(callee)`` gives the summary of any method outside
        the component; components are passed callees first, so it is always there.
        A summary is ``{"return": <abstract value as JSON>, "outcomes": [...]}``.
        """
        ...

    def fuzz(self, program: Program, logical: str, *, seed: int, budget: int) -> dict:
        """Fuzz one method: ``{"seed", "budget", "runs": [...], "calls": [...]}``.

        Must be deterministic for a given ``seed``.
        """
        ...


def method_seed(seed: int, logical: str) -> int:
    """The fuzzing seed of one method, so a method's runs don't depend on which
    other methods were fuzzed before it."""
    h = hashlib.sha256(f"{seed}:{logical}".encode("utf-8")).digest()
    return int.from_bytes(h[:4], "big")


def _callers_in(graph: dict) -> dict[str, set[str]]:
    callers = defaultdict(set)
    for m, entry in graph.items():
        for c in entry["callees"]:
            callers[c].add(m)
    return callers


def call_graph_invalidation(old_graph: dict, new: Program) -> tuple[Diff, set[str]]:
    """The methods call-graph invalidation redoes, given the stored call graph.

    That is every added or edited method and every transitive caller of an added,
    edited or removed method. Callers are taken from both the old and the new
    call graph, so a method whose only path to the edit was through a call that
    the edit removed is also redone.
    """
    old_hashes = {m: e["code_hash"] for m, e in old_graph.items()}
    d = diff(old_hashes, hashes(new))
    roots = set(d.changed)

    affected = set(d.added | d.edited)
    affected |= new.transitive_callers(roots)

    old_callers = _callers_in(old_graph)
    todo, seen = list(roots), set()
    while todo:
        for c in old_callers.get(todo.pop(), ()):
            if c not in seen:
                seen.add(c)
                todo.append(c)
    affected |= seen

    return d, affected & new.methods.keys()


@dataclass
class Stats:
    approach: str
    methods: int = 0
    analysed: int = 0
    fuzzed: int = 0
    kept: int = 0
    removed: int = 0
    analyse_seconds: float = 0.0
    fuzz_seconds: float = 0.0
    total_seconds: float = 0.0
    diff: dict = field(default_factory=dict)

    def as_row(self) -> dict:
        return {k: v for k, v in self.__dict__.items() if k != "diff"} | {
            f"diff_{k}": len(v) for k, v in self.diff.items()
        }


def run(
    store: Store,
    program: Program,
    backend: Backend,
    *,
    redo: Iterable[str] | None,
    approach: str,
    seed: int = 0,
    budget: int = 1000,
    d: Diff | None = None,
) -> Stats:
    """Bring ``store`` up to date with ``program``.

    ``redo`` are the methods whose summary and fuzzer runs are computed again;
    ``None`` means all of them. A method without a saved record is always redone.
    """
    start = time.perf_counter()
    stats = Stats(approach=approach, methods=len(program.methods))
    if d is not None:
        stats.diff = {
            "added": sorted(d.added),
            "removed": sorted(d.removed),
            "edited": sorted(d.edited),
        }

    redo = set(program.methods) if redo is None else set(redo)
    # The graph may outlive a missing record. Check existence without loading JSON.
    stored = store.callgraph()
    redo |= program.methods.keys() - stored.keys()
    redo.update(
        m for m in program.methods if m not in redo and not store.path_of(m).is_file()
    )

    meta = store.meta()
    if meta and (meta.get("seed"), meta.get("budget")) != (seed, budget):
        raise ValueError(
            f"{store.root} was fuzzed with seed={meta.get('seed')} "
            f"budget={meta.get('budget')}, not seed={seed} budget={budget}"
        )

    for logical in set(store.callgraph()) - program.methods.keys():
        store.delete(logical)
        stats.removed += 1

    for component in program.sccs():
        if not redo.intersection(component):
            stats.kept += len(component)
            continue

        t = time.perf_counter()
        summaries = backend.summarise(program, component, store.summary)
        stats.analyse_seconds += time.perf_counter() - t
        stats.analysed += len(component)

        for logical in component:
            info = program.methods[logical]
            summary = summaries[logical]
            fuzz = None
            if needs_fuzzing(summary):
                t = time.perf_counter()
                fuzz = backend.fuzz(
                    program, logical, seed=method_seed(seed, logical), budget=budget
                )
                stats.fuzz_seconds += time.perf_counter() - t
                stats.fuzzed += 1
            store.put(
                logical,
                make_record(
                    revision=info.id,
                    code_hash=info.code_hash,
                    summary=summary,
                    fuzz=fuzz,
                ),
            )

    store.set_callgraph(program)
    store.set_meta(seed=seed, budget=budget, revision_methods=len(program.methods))
    stats.total_seconds = time.perf_counter() - start
    return stats


def run_full(store: Store, program: Program, backend: Backend, **kw) -> Stats:
    """Analyse and fuzz everything. ``store`` should be empty."""
    return run(store, program, backend, redo=None, approach="full", **kw)


def run_call_graph(store: Store, program: Program, backend: Backend, **kw) -> Stats:
    d, redo = call_graph_invalidation(store.callgraph(), program)
    return run(store, program, backend, redo=redo, approach="call-graph", d=d, **kw)
