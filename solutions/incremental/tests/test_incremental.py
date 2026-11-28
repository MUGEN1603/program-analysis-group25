"""Tests for the program model, the store and call-graph invalidation."""

import json
import random
from pathlib import Path

import program as pg
import pytest
from hypothesis import given
from hypothesis import strategies as st
from invalidation import (
    call_graph_invalidation,
    method_seed,
    run_call_graph,
    run_full,
)
from program import MethodInfo, Program, StaleCallError, diff, hashes
from store import CONFIRMED, UNCONFIRMED, Store, make_record, method_filename

ROOT = Path(__file__).parents[3]
DECOMPILED = ROOT / "target" / "decompiled"
C = "jpamb.cases.T."


# -- names -------------------------------------------------------------------


@pytest.mark.parametrize(
    "mid, logical, rev",
    [
        (C + "fooRev0:(I)I", C + "foo:(I)I", 0),
        (C + "fooRev12:([II)V", C + "foo:([II)V", 12),
        (C + "fooCopy3Rev1:(I)I", C + "fooCopy3:(I)I", 1),
        (C + "foo:(I)I", C + "foo:(I)I", None),
        (C + "Revenue:(I)I", C + "Revenue:(I)I", None),
    ],
)
def test_logical_name(mid, logical, rev):
    assert pg.logical_name(mid) == logical
    assert pg.revision_of(mid) == rev


# -- code hash ---------------------------------------------------------------


def invoke(name, offset):
    return {
        "access": "static",
        "method": {
            "args": ["int"],
            "is_interface": False,
            "name": name,
            "ref": {"kind": "class", "name": "jpamb/cases/T"},
            "returns": "int",
        },
        "offset": offset,
        "opr": "invoke",
    }


def code(*ops, shift=0):
    bytecode = []
    for i, op in enumerate(ops):
        bytecode.append({**op, "offset": i * 3 + shift})
    return {"bytecode": bytecode, "exceptions": []}


def test_hash_ignores_callee_revision():
    a = code(invoke("helperRev0", 0), {"opr": "return", "type": "int"})
    b = code(invoke("helperRev1", 0), {"opr": "return", "type": "int"})
    assert pg.code_hash(a) == pg.code_hash(b)


def test_hash_ignores_offsets_but_not_targets():
    load = {"opr": "load", "index": 0, "type": "int"}
    ret = {"opr": "return", "type": "int"}

    def with_goto(target_index, shift):
        c = code(load, {"opr": "goto", "target": None}, ret, shift=shift)
        c["bytecode"][1]["target"] = target_index
        return c

    assert pg.code_hash(with_goto(2, 0)) == pg.code_hash(with_goto(2, 100))
    assert pg.code_hash(with_goto(2, 0)) != pg.code_hash(with_goto(0, 0))


def test_hash_preserves_decoded_exception_indices():
    a = code(*[{"opr": "return", "type": "int"}] * 5)
    a["exceptions"] = [{"start": 0, "end": 2, "handler": 3, "catchType": None}]
    assert pg.normalise_code(a)["exceptions"] == a["exceptions"]


def test_hash_sees_a_retargeted_jump_after_offset_changes():
    # Both decoded methods are valid: the changed branch returns 9 instead of 8.
    def body(target, offsets):
        ops = [
            {"opr": "push", "value": {"type": "integer", "value": 0}},
            {"opr": "ifz", "condition": "eq", "target": target},
        ]
        for n in (7, 8, 9):
            ops += [
                {"opr": "push", "value": {"type": "integer", "value": n}},
                {"opr": "return", "type": "int"},
            ]
        return {
            "bytecode": [dict(op, offset=o) for op, o in zip(ops, offsets, strict=True)]
        }

    assert pg.code_hash(body(4, [0, 1, 4, 6, 7, 9, 10, 12])) != pg.code_hash(
        body(6, [0, 3, 6, 8, 9, 11, 12, 14])
    )


def test_hash_sees_constant_edit():
    push = lambda v: {"opr": "push", "value": {"type": "integer", "value": v}}
    ret = {"opr": "return", "type": "int"}
    assert pg.code_hash(code(push(1), ret)) != pg.code_hash(code(push(2), ret))


# -- the real benchmark -------------------------------------------------------


@pytest.fixture(scope="module")
def real():
    return Program.load(DECOMPILED)


def test_real_incremental_methods(real):
    inc = {m for m in real.methods if ".Incremental." in m}
    assert len(inc) == 20
    assert all(real.methods[m].revision == 0 for m in inc)
    assert real.callees["jpamb.cases.Incremental.lcmOf:([I)I"] == {
        "jpamb.cases.Incremental.lcm:(II)I"
    }


def test_real_recursion(real):
    assert real.is_recursive("jpamb.cases.Incremental.gcd:(II)I")
    assert real.is_recursive("jpamb.cases.Calls.fib:(I)I")
    wheel = next(c for c in real.sccs() if "jpamb.cases.Calls.wheelRimA:(II)I" in c)
    assert len(wheel) == 3


def test_real_sccs_are_bottom_up(real):
    seen = set()
    for comp in real.sccs():
        for m in comp:
            assert real.callees[m] <= seen | set(comp)
        seen |= set(comp)
    assert seen == real.methods.keys()


def test_real_reading_twice_gives_same_hashes(real):
    assert hashes(real) == hashes(Program.load(DECOMPILED))


# -- revisions ----------------------------------------------------------------


def mi(name, rev, calls=(), h=None):
    mid = f"{C}{name}Rev{rev}:(I)I" if rev is not None else f"{C}{name}:(I)I"
    return MethodInfo(
        id=mid,
        logical=pg.logical_name(mid),
        revision=rev,
        code_hash=h or f"h-{name}",
        calls=tuple(f"{C}{c}:(I)I" for c in calls),
    )


def L(name):
    return f"{C}{name}:(I)I"


def methods(*ms):
    return {m.id: m for m in ms}


def test_revision_selection():
    ms = methods(
        mi("a", 0, ["bRev0"]),
        mi("b", 0),
        mi("a", 1, ["bRev1"]),
        mi("b", 1, h="h-b1"),
        mi("lib", None),
    )
    p0 = Program.from_methods(ms, 0)
    p1 = Program.from_methods(ms, 1)
    assert p0.methods[L("b")].id == C + "bRev0:(I)I"
    assert p1.methods[L("b")].id == C + "bRev1:(I)I"
    assert L("lib") in p0.methods and L("lib") in p1.methods
    d = diff(hashes(p0), hashes(p1))
    assert d.edited == {L("b")} and not d.added and not d.removed


def test_stale_call_is_an_error():
    ms = methods(mi("a", 0, ["bRev0"]), mi("b", 0), mi("b", 1))
    with pytest.raises(StaleCallError):
        Program.from_methods(ms, 1)
    assert Program.from_methods(ms, 1, strict=False).callees[L("a")] == {L("b")}


# -- call-graph invalidation ----------------------------------------------------


def prog(edges: dict[str, list[str]], hashes_: dict[str, str] | None = None):
    hashes_ = hashes_ or {}
    ms = {
        L(m): MethodInfo(
            id=L(m),
            logical=L(m),
            revision=None,
            code_hash=hashes_.get(m, "h0"),
            calls=tuple(L(c) for c in cs),
        )
        for m, cs in edges.items()
    }
    return Program(ms, {L(m): frozenset(L(c) for c in cs) for m, cs in edges.items()})


DIAMOND = {"top": ["l", "r"], "l": ["bot"], "r": ["bot"], "bot": [], "other": []}


def test_call_graph_diamond():
    old = prog(DIAMOND)
    new = prog(DIAMOND, {"l": "h1"})
    d, redo = call_graph_invalidation(old.to_json(), new)
    assert d.edited == {L("l")}
    assert redo == {L("l"), L("top")}


def test_call_graph_cycle():
    edges = {"main": ["a"], "a": ["b"], "b": ["a", "leaf"], "leaf": []}
    _, redo = call_graph_invalidation(
        prog(edges).to_json(), prog(edges, {"leaf": "h1"})
    )
    assert redo == {L("leaf"), L("b"), L("a"), L("main")}


def test_call_graph_removed_call():
    old = prog({"a": ["b"], "b": [], "c": ["a"]})
    new = prog({"a": [], "c": ["a"]}, {"a": "h1"})
    d, redo = call_graph_invalidation(old.to_json(), new)
    assert d.removed == {L("b")} and d.edited == {L("a")}
    assert redo == {L("a"), L("c")}


@st.composite
def st_graph(draw):
    n = draw(st.integers(1, 8))
    names = [f"m{i}" for i in range(n)]
    edges = {m: draw(st.lists(st.sampled_from(names), max_size=3)) for m in names}
    edited = draw(st.sets(st.sampled_from(names)))
    return edges, edited


@given(st_graph())
def test_call_graph_redo_is_edited_plus_reachers(g):
    edges, edited = g
    old = prog(edges)
    new = prog(edges, {m: "h1" for m in edited})
    _, redo = call_graph_invalidation(old.to_json(), new)

    def reaches(m, seen=()):
        return any(
            c in edited or (c not in seen and reaches(c, seen + (m,))) for c in edges[m]
        )

    expected = {L(m) for m in edges if m in edited or reaches(m)}
    assert redo == expected


# -- store --------------------------------------------------------------------


def test_method_filename_is_safe_and_case_distinct():
    a = method_filename("jpamb.cases.T.foo:(Ljava/lang/String;)V")
    b = method_filename("jpamb.cases.T.Foo:(Ljava/lang/String;)V")
    assert not set(a) & set(':/\\*?"<>|')
    assert a.lower() != b.lower()


def test_record_status():
    summary = {
        "return": {"kind": "int"},
        "outcomes": ["ok", "divide by zero", "assertion error"],
    }
    fuzz = {"runs": [{"args": [0], "outcome": "divide by zero"}], "calls": []}
    rec = make_record(revision="x", code_hash="h", summary=summary, fuzz=fuzz)
    assert rec["status"] == {
        "assertion error": UNCONFIRMED,
        "divide by zero": CONFIRMED,
    }
    assert rec["summary"]["outcomes"] == ["assertion error", "divide by zero", "ok"]
    same = make_record(
        revision="y",
        code_hash="h2",
        summary=dict(summary, outcomes=list(reversed(summary["outcomes"]))),
        fuzz=None,
    )
    assert same["summary_digest"] == rec["summary_digest"]


def test_store_roundtrip_and_copy(tmp_path):
    s = Store(tmp_path / "s")
    rec = make_record(
        revision="r",
        code_hash="h",
        summary={"return": None, "outcomes": ["ok"]},
        fuzz=None,
    )
    s.put(L("a"), rec)
    assert (tmp_path / "s" / ".gitignore").exists()
    fresh = Store(tmp_path / "s")
    assert fresh.get(L("a"))["summary_digest"] == rec["summary_digest"]
    assert fresh.get(L("missing")) is None
    assert list(fresh.logicals()) == [L("a")]
    c = fresh.copy_to(tmp_path / "c")
    c.delete(L("a"))
    assert L("a") not in c and L("a") in Store(tmp_path / "s")
    assert not list((tmp_path / "s" / "methods").glob("*.tmp"))


# -- running the approaches with a stand-in backend ----------------------------


class FakeBackend:
    """A deterministic stand-in for the analysis and the fuzzer.

    A method's outcomes are its own (from ``own``) plus those of its callees, so
    an edit can change the summaries of callers, like the real analysis.
    """

    def __init__(self, own: dict[str, list[str]]):
        self.own = own
        self.summarised: list[str] = []
        self.fuzzed: list[str] = []

    def summarise(self, program, component, summary_of):
        outcomes = set()
        for m in component:
            outcomes |= set(self.own.get(m, ["ok"]))
            for c in program.callees[m] - set(component):
                outcomes |= set(summary_of(c)["outcomes"])
        self.summarised += component
        return {
            m: {"return": {"kind": "int"}, "outcomes": sorted(outcomes)}
            for m in component
        }

    def fuzz(self, program, logical, *, seed, budget):
        self.fuzzed.append(logical)
        r = random.Random(seed)
        runs = [{"args": [r.randint(-5, 5)], "outcome": "ok"} for _ in range(budget)]
        for o in self.own.get(logical, []):
            if o != "ok":
                runs[0]["outcome"] = o
        return {"seed": seed, "budget": budget, "runs": runs, "calls": []}


def test_call_graph_matches_full(tmp_path):
    edges = {"top": ["l", "r"], "l": ["bot"], "r": ["bot"], "bot": [], "other": []}
    own0 = {L("bot"): ["ok"], L("other"): ["ok", "divide by zero"]}
    own1 = {L("bot"): ["ok", "assertion error"], L("other"): ["ok", "divide by zero"]}
    p0 = prog(edges)
    p1 = prog(edges, {"bot": "h1"})

    base = Store(tmp_path / "base")
    run_full(base, p0, FakeBackend(own0), budget=5)

    inc = base.copy_to(tmp_path / "cg")
    backend = FakeBackend(own1)
    stats = run_call_graph(inc, p1, backend, budget=5)

    ref = Store(tmp_path / "full")
    run_full(ref, p1, FakeBackend(own1), budget=5)

    assert Store(inc.root).snapshot() == Store(ref.root).snapshot()
    assert set(backend.summarised) == {L("bot"), L("l"), L("r"), L("top")}
    assert stats.analysed == 4 and stats.kept == 1
    # "other" was not edited and keeps its saved fuzzer runs
    assert stats.fuzzed == 4 and L("other") not in backend.fuzzed
    assert json.loads(inc.path_of(L("other")).read_text())["fuzz"][
        "seed"
    ] == method_seed(0, L("other"))


def test_unchanged_program_redoes_nothing(tmp_path):
    p = prog(DIAMOND)
    s = Store(tmp_path / "s")
    run_full(s, p, FakeBackend({}), budget=3)
    backend = FakeBackend({})
    stats = run_call_graph(Store(s.root), p, backend, budget=3)
    assert stats.analysed == 0 and backend.summarised == []


def test_seed_mismatch_is_an_error(tmp_path):
    s = Store(tmp_path / "s")
    run_full(s, prog(DIAMOND), FakeBackend({}), budget=3)
    with pytest.raises(ValueError):
        run_call_graph(Store(s.root), prog(DIAMOND), FakeBackend({}), budget=4)


def test_missing_method_record_is_rebuilt(tmp_path):
    program = prog(DIAMOND)
    store = Store(tmp_path / "results")
    run_full(store, program, FakeBackend({}), budget=3)
    store.path_of(L("other")).unlink()

    reopened = Store(store.root)
    stats = run_call_graph(reopened, program, FakeBackend({}), budget=3)
    assert stats.analysed == 1
    assert reopened.get(L("other")) is not None


@pytest.mark.parametrize("destination", [".", "..", "child"])
def test_store_copy_rejects_overlapping_paths(tmp_path, destination):
    store = Store(tmp_path / "results")
    store.set_meta(seed=3)
    with pytest.raises(ValueError, match="overlap"):
        store.copy_to(store.root / destination)
    assert store.meta()["seed"] == 3


def test_concurrent_record_writes_publish_complete_json(tmp_path, monkeypatch):
    from concurrent.futures import ThreadPoolExecutor
    from threading import Barrier

    barrier = Barrier(2)
    dump = json.dump

    def simultaneous_dump(*args, **kwargs):
        dump(*args, **kwargs)
        barrier.wait(timeout=5)

    monkeypatch.setattr(json, "dump", simultaneous_dump)
    store = Store(tmp_path)
    with ThreadPoolExecutor(max_workers=2) as writers:
        list(writers.map(lambda n: Store(tmp_path).put("method", {"n": n}), [1, 2]))
    assert store.get("method")["n"] in {1, 2}
