import itertools
import json
import shutil
import subprocess
import sys
from dataclasses import asdict
from pathlib import Path

import pytest
from dynamic import binary, execute_scalar, fuzz_input
from recorded_calls import LeafReturn, check_leaf_edit
from scalar_execution import ScalarBytecode

import jpamb
import jvm

ROOT = Path(__file__).resolve().parents[3]
FIXTURES = Path(__file__).parent / "fixtures"
CLASS = "jpamb.cases.Incremental."
METHODS = {
    name: jvm.AbsMethodID.decode(f"{CLASS}{name}Rev0:({'I' * arity})I")
    for name, arity in (
        ("pageSize", 1),
        ("pageCount", 2),
        ("itemsOnPage", 3),
        ("lastPageItems", 2),
    )
}
LOGICAL = {
    method.encode(): method.encode().replace("Rev0:", ":")
    for method in METHODS.values()
}
LEAF = LOGICAL[METHODS["pageSize"].encode()]
JSON_PATH = Path("target/decompiled/jpamb/cases/Incremental.json")


@pytest.fixture(scope="module")
def baseline():
    return ScalarBytecode(
        jpamb.Suite(ROOT), jpamb.Effect(None), revision="team-957d2e6"
    )


def run(snapshot, method, args, limit=200):
    return execute_scalar(snapshot, METHODS[method], args, limit)


@pytest.mark.parametrize(
    "x,value,path",
    [
        (0, 10, (0, 1, 2, 3)),
        (20, 20, (0, 1, 4, 5, 6, 9, 10)),
        (500, 50, (0, 1, 4, 5, 6, 7, 8)),
    ],
)
def test_leaf_value_path_and_exact_fuel(baseline, x, value, path):
    result = run(baseline, "pageSize", (x,), len(path))
    assert result.entry_path == path
    assert result.leaf_return() == LeafReturn(value, len(path))
    assert result.calls == ()
    for fuel in range(len(path)):
        stopped = run(baseline, "pageSize", (x,), fuel)
        assert (stopped.outcome, stopped.steps, stopped.entry_path) == (
            "step limit reached",
            fuel,
            path[:fuel],
        )
        assert stopped.leaf_return() is None


def test_nested_calls_keep_occurrences_parents_and_operands(baseline):
    outer = [95, 10]
    result = run(baseline, "lastPageItems", outer)
    outer.clear()
    assert result.arguments == (95, 10)
    assert (result.outcome, result.steps, result.entry_path) == (
        5,
        95,
        tuple(range(11)),
    )
    expected = [
        ("pageCount", None, 2, (95, 10), 10),
        ("pageSize", 0, 9, (10,), 10),
        ("itemsOnPage", None, 9, (9, 95, 10), 5),
        ("pageCount", 2, 2, (95, 10), 10),
        ("pageSize", 3, 9, (10,), 10),
        ("pageSize", 2, 16, (10,), 10),
    ]
    assert [
        (c.method, c.parent, c.site, c.arguments, c.outcome) for c in result.calls
    ] == [(METHODS[m].encode(), p, s, a, v) for m, p, s, a, v in expected]
    assert result.leaf_return() is None
    assert result.replay_trial(LOGICAL).calls is None
    for limit in range(result.steps):
        interrupted = run(baseline, "lastPageItems", (95, 10), limit)
        assert (interrupted.steps, interrupted.outcome) == (limit, "step limit reached")
        assert interrupted.replay_trial(LOGICAL).calls is None
        reached = [c for c in result.calls if c.start <= limit]
        assert len(interrupted.calls) == len(reached)
        for actual, full in zip(interrupted.calls, reached, strict=True):
            if full.end <= limit:
                assert actual == full
            else:
                assert (actual.start, actual.arguments, actual.end, actual.outcome) == (
                    full.start,
                    full.arguments,
                    None,
                    None,
                )
    assert run(baseline, "lastPageItems", (95, 10), result.steps).outcome == 5


def test_exception_propagates_only_at_throw(baseline):
    result = run(baseline, "lastPageItems", (-1, 10))
    assert result.steps == 11
    assert result.outcome == result.calls[0].outcome == "assertion error"
    assert result.calls[0].end == result.steps
    before_throw = run(baseline, "lastPageItems", (-1, 10), result.steps - 1)
    assert before_throw.outcome == "step limit reached"
    assert before_throw.calls[0].outcome is None


def edited_snapshot(tmp_path, name, change, base=ROOT, method="pageSizeRev0"):
    raw = json.loads((base / JSON_PATH).read_text())
    leaf = next(m for m in raw["methods"] if m["name"] == method)
    change(leaf)
    target = tmp_path / name / JSON_PATH
    target.parent.mkdir(parents=True)
    target.write_text(json.dumps(raw))
    return ScalarBytecode(
        jpamb.Suite(tmp_path / name), jpamb.Effect(None), revision=name
    )


def test_real_leaf_edit_and_cold_caller(baseline, tmp_path):
    # Only the default size on nonpositive requests changes, from 10 to 11.
    def change(leaf):
        literal = leaf["code"]["bytecode"][2]["value"]
        assert literal["value"] == 10
        literal["value"] = 11

    edited = edited_snapshot(tmp_path, "default-eleven", change)
    versions = {x.revision: x for x in (baseline, edited)}

    def replay(revision, logical, args):
        assert logical == LEAF
        return run(versions[revision], "pageSize", args).leaf_return()

    for args, action, old_value, new_value in [
        ((95, 10), "reuse", 10, 10),
        ((95, 0), "rerun", 10, 9),
    ]:
        old = run(baseline, "pageCount", args)
        trial = old.replay_trial(LOGICAL)
        assert (trial.arguments, trial.calls[0].arguments) == (args, (args[1],))
        assert check_leaf_edit(trial, edited.revision, LEAF, replay).action == action
        fresh = run(edited, "pageCount", args)
        assert (old.outcome, fresh.outcome) == (old_value, new_value)
        if action == "reuse":
            assert (old.entry_path, old.steps, old.calls) == (
                fresh.entry_path,
                fresh.steps,
                fresh.calls,
            )
    assert run(baseline, "pageCount", (95, 10)).replay_trial({}) is None


def test_unsupported_handler_is_inconclusive(baseline, tmp_path):
    def add_handler(leaf):
        leaf["code"]["exceptions"] = [
            {"start": 0, "end": 1, "target": 2, "catch": None}
        ]

    edited = edited_snapshot(tmp_path, "has-handler", add_handler)
    result = run(edited, "pageCount", (95, 10))
    assert result.outcome == "unsupported"
    assert "exception handlers" in result.diagnostic
    assert result.replay_trial(LOGICAL).calls is None
    assert run(edited, "pageSize", (10,)).leaf_return() is None


def test_new_descendant_invalidates_reuse_across_two_edits(baseline, tmp_path):
    # pageSize(10) still returns 10 through gcd(10,10). Recompute the caller
    # to retain this dependency before changing gcd in the following snapshot.
    raw = json.loads((ROOT / JSON_PATH).read_text())
    lcm = next(m for m in raw["methods"] if m["name"] == "lcmRev0")
    invoke = next(
        op
        for op in lcm["code"]["bytecode"]
        if op["opr"] == "invoke" and op["method"]["name"] == "gcdRev0"
    )

    def introduce_call(method):
        code = method["code"]
        code["bytecode"] = [
            {"offset": 0, "opr": "load", "type": "int", "index": 0},
            {"offset": 1, "opr": "load", "type": "int", "index": 0},
            {**invoke, "offset": 2},
            {"offset": 5, "opr": "return", "type": "int"},
        ]
        code["max_stack"] = 2

    first = edited_snapshot(tmp_path, "delegate", introduce_call)
    saved = run(baseline, "pageCount", (95, 10)).replay_trial(LOGICAL)

    def replay(revision, logical, args):
        snapshots = {snap.revision: snap for snap in [baseline, first]}
        return run(snapshots[revision], "pageSize", args).leaf_return()

    assert check_leaf_edit(saved, first.revision, LEAF, replay).action == "rerun"
    refreshed = run(first, "pageCount", (95, 10))
    assert refreshed.outcome == 10
    assert [(c.parent, c.arguments) for c in refreshed.calls] == [
        (None, (10,)),
        (0, (10, 10)),
        (1, (10, 0)),  # recursive gcd invocation
    ]
    gcd = refreshed.calls[1].method
    ids = {**LOGICAL, gcd: CLASS + "gcd:(II)I"}
    assert refreshed.replay_trial(ids).calls is None

    def change_gcd(method):
        method["code"]["bytecode"] = [
            {"offset": 0, "opr": "push", "value": {"type": "integer", "value": 5}},
            {"offset": 1, "opr": "return", "type": "int"},
        ]

    second = edited_snapshot(
        tmp_path, "change-gcd", change_gcd, first.suite.workdir, "gcdRev0"
    )
    assert (
        check_leaf_edit(
            refreshed.replay_trial(ids), second.revision, ids[gcd], replay
        ).action
        == "rerun"
    )
    assert run(second, "pageCount", (95, 10)).outcome == 19


@pytest.mark.parametrize(
    "op,a,b,expected",
    [
        ("Div", -7, 3, -2),
        ("Div", 7, -3, -2),
        ("Div", -(2**31), -1, -(2**31)),
        ("Rem", -7, 3, -1),
        ("Rem", 7, -3, 1),
        ("Rem", -(2**31), -1, 0),
        ("Div", 1, 0, "divide by zero"),
        ("Rem", 1, 0, "divide by zero"),
        ("Sub", -(2**31), 1, 2**31 - 1),
        ("Add", 2**31 - 1, 1, -(2**31)),
        ("Mul", 2**30, 4, 0),
    ],
)
def test_jvm_arithmetic(op, a, b, expected):
    assert binary(jvm.BinaryOpr[op], a, b) == expected


@pytest.mark.parametrize(
    "args,limit", [((1, 2), 4), ((True,), 4), ((2**31,), 4), ((0,), -1)]
)
def test_invalid_trial_rejected(baseline, args, limit):
    with pytest.raises(ValueError):
        run(baseline, "pageSize", args, limit)


def test_starter_generator_at_inclusive_upper_bound():
    class UpperBound:
        def randint(self, lower, upper):
            return upper

    inputs = fuzz_input(UpperBound(), METHODS["pageSize"])
    assert inputs.values == [jpamb.case.Int(2**31 - 1)]


@pytest.mark.parametrize(
    "name,args,steps,status",
    [
        ("pageSize", "(20)", 7, "ok"),
        ("lastPageItems", "(95, 10)", 95, "ok"),
        ("lastPageItems", "(-1, 10)", 11, "assertion error"),
    ],
)
def test_interpreter_entry_emits_reconstructible_trace(
    name, args, steps, status, monkeypatch, capsys
):
    from dynamic import interpret

    import sexpr
    from jpamb.interpret import Response

    monkeypatch.chdir(ROOT)
    monkeypatch.setattr(
        sys, "argv", ["dynamic-interpreter", METHODS[name].encode(), args, "200"]
    )
    interpret()
    response, warnings = Response.parse(capsys.readouterr().out)
    assert not warnings
    assert len(response.steps) == steps
    cursor = sexpr.cursor(response.init.state)
    for step in response.steps:
        sexpr.iapply(cursor, step.edits)
    assert cursor.value == status


def test_nested_fixture_is_generated_by_bytecode(baseline):
    result = run(baseline, "lastPageItems", (95, 10))
    assert json.loads(json.dumps(asdict(result))) == json.loads(
        (FIXTURES / "pagination_trial.json").read_text()
    )


@pytest.mark.skipif(
    shutil.which("java") is None, reason="requires the Java source launcher"
)
def test_pagination_against_jvm(baseline):
    requests = (-(2**31), -1, 0, 1, 9, 10, 49, 50, 51, 95, 100, 2**31 - 1)
    items = (-(2**31), -1, 0, 1, 9, 10, 50, 95, 100, 2**31 - 1)
    pages = (-1, 0, 1, 9, 10, 2**31 - 1)
    domains = {
        "pageSize": (requests,),
        "pageCount": (items, requests),
        "lastPageItems": (items, requests),
        "itemsOnPage": (pages, items, requests),
    }
    cases = [
        (name, args)
        for name, domain in domains.items()
        for args in itertools.product(*domain)
    ]
    assert len(cases) == 972
    inputs = "".join(" ".join(map(str, (name, *args))) + "\n" for name, args in cases)
    oracle = subprocess.run(
        [
            "java",
            "-ea",
            "-cp",
            str(ROOT / "target/classes"),
            str(FIXTURES / "PaginationOracle.java"),
        ],
        input=inputs,
        capture_output=True,
        text=True,
        check=True,
        timeout=30,
    )
    for (name, args), expected in zip(cases, oracle.stdout.splitlines(), strict=True):
        assert str(run(baseline, name, args).outcome) == expected, (name, args)
