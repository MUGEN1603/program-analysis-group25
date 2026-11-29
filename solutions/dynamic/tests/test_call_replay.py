"""Campaign-level checks using executable JVM2JSON and the production scheduler."""

import json

import pytest
from array_values import IntArray
from campaign import Config
from campaign_io import decode_records, encode_records
from campaign_snapshot import Snapshot
from conftest import scripted
from hybrid import update

INT = "int"
ARRAY = {"kind": "array", "type": INT}


def load(slot, kind=INT):
    return {"opr": "load", "index": slot, "type": kind}


def push(n):
    return {"opr": "push", "value": {"type": "integer", "value": n}}


def ret(kind=INT):
    return {"opr": "return", "type": kind}


def call(name, args, returns):
    return {
        "opr": "invoke",
        "access": "static",
        "method": {
            "name": name,
            "args": args,
            "returns": returns,
            "ref": {"kind": "class", "name": "Replay"},
        },
    }


def method(name, params, returns, ops):
    return {
        "name": name,
        "access": ["static"],
        "params": [{"type": t, "annotations": []} for t in params],
        "returns": {"type": returns},
        "code": {
            "max_stack": 5,
            "max_locals": len(params),
            "exceptions": [],
            "bytecode": [dict(op, offset=i) for i, op in enumerate(ops)],
        },
    }


def snapshot(folder, methods):
    folder.mkdir()
    (folder / "Replay.json").write_text(
        json.dumps(
            {
                "name": "Replay",
                "super": {"name": "java/lang/Object"},
                "methods": methods,
            }
        )
    )
    return Snapshot.load(folder)


def test_nested_replay_refreshes_subtree_for_second_edit(tmp_path):
    key = "Replay.outer:(I)I"
    # outer(0) calls middle(1) twice. The first edit adds a nested call while
    # preserving the five instructions spent in middle.
    outer = method(
        "outer",
        [INT],
        INT,
        [
            load(0),
            push(1),
            {"opr": "binary", "operant": "add", "type": INT},
            call("middle", [INT], INT),
            call("middle", [INT], INT),
            ret(),
        ],
    )
    identity = method("leaf", [INT], INT, [load(0), ret()])
    before = method(
        "middle",
        [INT],
        INT,
        [
            load(0),
            {"opr": "goto", "target": 2},
            {"opr": "goto", "target": 3},
            {"opr": "goto", "target": 4},
            ret(),
        ],
    )
    after = method("middle", [INT], INT, [load(0), call("leaf", [INT], INT), ret()])
    old = snapshot(tmp_path / "old", [outer, before, identity])
    middle = snapshot(tmp_path / "middle", [outer, after, identity])
    new = snapshot(
        tmp_path / "new", [outer, after, method("leaf", [INT], INT, [push(7), ret()])]
    )
    cfg = Config(1, 6, 40)
    saved = update(None, old, {}, {key}, cfg, "full").records
    first = update(old, middle, saved, {key}, cfg, "behaviour")
    assert first.decisions[key].action == "reuse"
    assert first.records == update(None, middle, {}, {key}, cfg, "full").records
    assert [c.parent for c in first.records[key].trials[0].execution.calls] == [
        None,
        0,
        None,
        2,
    ]
    second = update(
        middle,
        new,
        decode_records(encode_records(first.records)),
        {key},
        cfg,
        "behaviour",
    )
    assert second.records == update(None, new, {}, {key}, cfg, "full").records
    decision = second.decisions[key]
    assert decision.action == "rerun"
    assert [(r.method, r.arguments, r.outcome) for r in decision.replays] == [
        ("Replay.middle:(I)I", (1,), 1),
        ("Replay.middle:(I)I", (1,), 7),
    ]


@pytest.mark.parametrize(
    "change,expected",
    [
        ("same", "reuse"),
        ("alias", "rerun"),
        ("write", "rerun"),
        ("same throw", "reuse"),
        ("different throw", "rerun"),
        ("write then throw", "rerun"),
    ],
)
def test_heap_and_exception_boundary(tmp_path, change, expected):
    # The first input array is invisible to the callee. Replay must preserve
    # references 2 and 3 even though they are the first two callee operands.
    key = "Replay.outer:([I[I[I)[I"
    params = [ARRAY, ARRAY]
    outer = method(
        "outer",
        [ARRAY] * 3,
        ARRAY,
        [load(1, "ref"), load(2, "ref"), call("helper", params, ARRAY), ret("ref")],
    )

    def helper(value, slot, change_exception, pad):
        ops = [
            push(pad),
            {"opr": "store", "type": INT, "index": 2},
            load(0, "ref"),
            push(0),
            push(value),
            {"opr": "array_store", "type": INT},
        ]
        if change_exception:
            ops += [
                load(0, "ref"),
                push(12),
                {"opr": "array_load", "type": INT},
                {"opr": "store", "type": INT, "index": 2},
            ]
        elif "throw" in change:
            ops += [
                push(1),
                push(0),
                {"opr": "binary", "operant": "div", "type": INT},
                {"opr": "store", "type": INT, "index": 2},
            ]
        m = method("helper", params, ARRAY, ops + [load(slot, "ref"), ret("ref")])
        m["code"]["max_locals"] = 3
        return m

    old = snapshot(tmp_path / "before", [outer, helper(1, 0, 0, 1)])
    new = snapshot(
        tmp_path / "after",
        [
            outer,
            helper(
                2 if change in ("write", "write then throw") else 1,
                int(change == "alias"),
                int(change == "different throw"),
                2,
            ),
        ],
    )
    left, right = IntArray(2, (1,)), IntArray(3, (1,))
    inputs = [(IntArray(1, (4,)), left, x) for x in [left, right, IntArray(0, ())]]
    cfg = Config(2, len(inputs), 40)
    ran = []
    run = scripted(inputs, ran)
    saved = {key: run(old, key, cfg)}
    result = update(old, new, saved, {key}, cfg, "behaviour", runner=run)
    assert result.decisions[key].action == expected
    assert len(ran) == (1 if expected == "reuse" else 2)
    replays = result.decisions[key].replays
    assert replays
    if change == "different throw":
        assert [r.outcome for r in replays] == ["divide by zero", "out of bounds"]
    if change == "alias":
        assert result.decisions[key].trial == 1
    if change in ("same throw", "write then throw"):
        assert all(r.outcome == "divide by zero" for r in replays)
    assert result.records[key] == run(new, key, cfg)


def test_heap_budget_includes_arrays_retained_only_by_caller(tmp_path):
    key = "Replay.outer:([II)I"
    outer = method(
        "outer",
        [ARRAY, INT],
        INT,
        [
            load(1),
            call("size", [INT], INT),
            ret(),
        ],
    )

    def size(n):
        return method(
            "size",
            [INT],
            INT,
            [
                push(n),
                {"opr": "newarray", "type": INT, "dim": 1},
                {"opr": "arraylength"},
                ret(),
            ],
        )

    old = snapshot(tmp_path / "old", [outer, size(1)])
    new = snapshot(tmp_path / "new", [outer, size(2)])
    cfg = Config(3, 1, 30)
    run = scripted([(IntArray(1, (0,) * 4095), 0)], [])
    saved = {key: run(old, key, cfg)}
    result = update(old, new, saved, {key}, cfg, "behaviour", runner=run)
    assert result.records[key] == run(new, key, cfg)
    decision = result.decisions[key]
    assert decision.action == "rerun"
    assert [r.outcome for r in decision.replays] == [1, "unsupported"]
    assert not decision.complete


def test_replay_uses_actual_boolean_stack_operand(tmp_path):
    key = "Replay.outer:()I"
    outer = method("outer", [], INT, [push(2), call("helper", ["boolean"], INT), ret()])
    old = snapshot(
        tmp_path / "old", [outer, method("helper", ["boolean"], INT, [push(0), ret()])]
    )
    new = snapshot(
        tmp_path / "new", [outer, method("helper", ["boolean"], INT, [load(0), ret()])]
    )
    cfg = Config(42, 1, 6)
    saved = update(None, old, {}, {key}, cfg, "full").records
    result = update(old, new, saved, {key}, cfg, "behaviour")
    assert result.records == update(None, new, {}, {key}, cfg, "full").records
    assert [r.outcome for r in result.decisions[key].replays] == [0, 2]


@pytest.mark.parametrize("extra_cells,action", [(0, "reuse"), (1, "rerun")])
def test_void_helper_allocation_affects_later_caller_budget(
    tmp_path, extra_cells, action
):
    key = "Replay.outer:([I)[I"
    outer = method(
        "outer",
        [ARRAY],
        ARRAY,
        [
            call("temporary", [], None),
            push(1),
            {"opr": "newarray", "type": INT, "dim": 1},
            ret("ref"),
        ],
    )

    def temporary(n, ignored):
        m = method(
            "temporary",
            [],
            None,
            [
                push(ignored),
                {"opr": "store", "type": INT, "index": 0},
                push(n),
                {"opr": "newarray", "type": INT, "dim": 1},
                {"opr": "store", "type": "ref", "index": 0},
                ret(None),
            ],
        )
        m["code"]["max_locals"] = 1
        return m

    old = snapshot(tmp_path / "old", [outer, temporary(1, 0)])
    new = snapshot(tmp_path / "new", [outer, temporary(1 + extra_cells, 1)])
    cfg = Config(6, 1, 30)
    run = scripted([(IntArray(1, (0,) * 4094),)], [])
    saved = {key: run(old, key, cfg)}
    result = update(old, new, saved, {key}, cfg, "behaviour", runner=run)
    assert result.records[key] == run(new, key, cfg)
    assert result.decisions[key].action == action
    assert [r.outcome for r in result.decisions[key].replays] == [None, None]
    outcome = result.records[key].trials[0].execution.outcome
    assert outcome == ("unsupported" if extra_cells else IntArray(3, (0,)))


@pytest.mark.parametrize(
    ("return_ops", "expected"),
    [
        ([{"opr": "push", "value": None}], IntArray(0, ())),
        ([load(0, "ref")], IntArray(1, (0,))),
        ([push(1), {"opr": "newarray", "type": INT, "dim": 1}], IntArray(2, (0,))),
    ],
    ids=["null", "argument", "new"],
)
def test_array_return_preserves_null_alias_or_fresh_reference(
    tmp_path, return_ops, expected
):
    key = "Replay.outer:([I)[I"
    outer = method(
        "outer",
        [ARRAY],
        ARRAY,
        [load(0, "ref"), call("copy", [ARRAY], ARRAY), ret("ref")],
    )

    def helper(ignored):
        m = method(
            "copy",
            [ARRAY],
            ARRAY,
            [
                push(ignored),
                {"opr": "store", "index": 1, "type": INT},
                *return_ops,
                ret("ref"),
            ],
        )
        m["code"]["max_locals"] = 2
        return m

    old = snapshot(tmp_path / "old", [outer, helper(0)])
    new = snapshot(tmp_path / "new", [outer, helper(1)])
    cfg = Config(1, 1, 30)
    run = scripted([(IntArray(1, (0,)),)], [])
    saved = {key: run(old, key, cfg)}
    result = update(old, new, saved, {key}, cfg, "behaviour", runner=run)
    assert result.decisions[key].action == "reuse"
    assert [r.outcome for r in result.decisions[key].replays] == [expected, expected]
    assert result.records[key] == run(new, key, cfg)


def test_nested_throw_refreshes_array_dependency_across_checkpoints(tmp_path):
    key = "Replay.outer:([I[I)V"
    outer = method(
        "outer",
        [ARRAY, ARRAY],
        None,
        [load(1, "ref"), call("caller", [ARRAY], None), ret(None)],
    )
    caller = method(
        "caller",
        [ARRAY],
        None,
        [load(0, "ref"), call("helper", [ARRAY], None), ret(None)],
    )

    def helper(target):
        return method(
            "helper",
            [ARRAY],
            None,
            [load(0, "ref"), call(target, [ARRAY], None), ret(None)],
        )

    def fail(name, written):
        return method(
            name,
            [ARRAY],
            None,
            [
                load(0, "ref"),
                push(0),
                push(written),
                {"opr": "array_store", "type": INT},
                push(0),
                push(0),
                {"opr": "binary", "type": INT, "operant": "div"},
                {"opr": "store", "type": INT, "index": 0},
                ret(None),
            ],
        )

    def revision(name, target, written):
        return snapshot(
            tmp_path / name,
            [outer, caller, helper(target), fail("left", 1), fail("right", written)],
        )

    before, middle, after = (
        revision("before", "left", 1),
        revision("middle", "right", 1),
        revision("after", "right", 2),
    )
    cfg = Config(8, 10, 40)
    saved = update(None, before, {}, {key}, cfg, "full").records
    first = update(before, middle, saved, {key}, cfg, "behaviour")
    assert first.decisions[key].action == "reuse"
    assert first.records == update(None, middle, {}, {key}, cfg, "full").records
    checked = decode_records(encode_records(first.records))
    assert all(
        t.execution.calls[-1].method == "Replay.right:([I)V"
        for t in checked[key].trials
    )
    second = update(middle, after, checked, {key}, cfg, "behaviour")
    assert second.records == update(None, after, {}, {key}, cfg, "full").records
    decision = second.decisions[key]
    assert decision.action == "rerun"
    assert decision.reason == "Caller-visible array contents changed"
    old_call, new_call = decision.replays[-2:]
    assert old_call.method == new_call.method == "Replay.caller:([I)V"
    assert old_call.outcome == new_call.outcome == "divide by zero"
    assert old_call.steps == new_call.steps
    assert old_call.arguments_after[0].values[0] == 1
    assert new_call.arguments_after[0].values[0] == 2
