"""Tests for saving abstract values and fuzzer calls in the store."""

import json

import pytest
from abstractions import MAX, MIN, Interval, SignInterval, SignSet
from hypothesis import given
from hypothesis import strategies as st
from static import BOT, Ref
from store import make_record, normalise_fuzz
from values import value_from_json, value_to_json

# -- abstract values ---------------------------------------------------------

ints = st.integers(MIN - 10, MAX + 10)
sign_sets = st.frozensets(st.sampled_from([-1, 0, 1])).map(SignSet)
intervals = st.tuples(ints, ints).map(lambda t: Interval.make(*t))
sign_intervals = st.tuples(sign_sets, intervals).map(lambda t: SignInterval.make(*t))
int_values = st.one_of(sign_sets, intervals, sign_intervals)
values = st.one_of(
    st.none(),
    st.just(BOT),
    int_values,
    st.builds(Ref, st.booleans(), st.one_of(st.just(BOT), int_values)),
)


@given(values)
def test_value_roundtrip(v):
    j = value_to_json(v)
    # It survives the trip through a file, and loads back to the same value.
    assert json.loads(json.dumps(j)) == j
    assert value_from_json(j) == v
    assert value_to_json(value_from_json(j)) == j


@given(values, values)
def test_equal_values_give_equal_json(a, b):
    assert (value_to_json(a) == value_to_json(b)) == (a == b)


@pytest.mark.parametrize(
    "value, j",
    [
        (None, {"kind": "void"}),
        (BOT, {"kind": "bot"}),
        (SignSet(frozenset([1, -1])), {"kind": "int", "sign": [-1, 1]}),
        (Interval.top(), {"kind": "int", "interval": [MIN, MAX]}),
        (Interval.bot(), {"kind": "int", "interval": None}),
        (
            SignInterval.make(SignSet.top(), Interval.make(0, 9)),
            {"kind": "int", "sign": [0, 1], "interval": [0, 9]},
        ),
        (
            Ref(True, SignInterval.make(SignSet.top(), Interval.make(0, MAX))),
            {
                "kind": "array",
                "null": True,
                "length": {"kind": "int", "sign": [0, 1], "interval": [0, MAX]},
            },
        ),
    ],
)
def test_value_json_format(value, j):
    assert value_to_json(value) == j


def test_unknown_value_is_rejected():
    with pytest.raises(TypeError):
        value_to_json(3)
    with pytest.raises(ValueError):
        value_from_json({"kind": "float"})


# -- fuzzer calls ------------------------------------------------------------

P = "jpamb.cases.Incremental.pageSize:(I)I"
Q = "jpamb.cases.Incremental.pageCount:(II)I"


def call(callee, args, value=None, outcome="ok"):
    result = {"outcome": outcome} | ({"value": value} if value is not None else {})
    return {"callee": callee, "args": args, "result": result}


def test_calls_saved_once_in_fixed_order():
    calls = [
        call(Q, [5, 2], 3),
        call(P, [10], 10),
        call(Q, [5, 2], 3),
        call(P, [0], 10),
    ]
    fuzz = {"seed": 1, "budget": 10, "runs": [], "calls": calls}
    out = normalise_fuzz(fuzz)
    assert len(out["calls"]) == 3
    assert out["calls"] == normalise_fuzz(dict(fuzz, calls=calls[::-1]))["calls"]
    assert out["seed"] == 1 and out["budget"] == 10
    assert fuzz["calls"] is calls and len(calls) == 4  # the input is not changed


def test_same_call_with_two_results_is_rejected():
    fuzz = {"runs": [], "calls": [call(P, [10], 10), call(P, [10], 20)]}
    with pytest.raises(ValueError, match="deterministic"):
        normalise_fuzz(fuzz)


def test_failing_call_kept_apart_from_ok_call():
    fuzz = {
        "runs": [],
        "calls": [call(Q, [1, 0], outcome="divide by zero"), call(Q, [1, 1], 1)],
    }
    assert len(normalise_fuzz(fuzz)["calls"]) == 2


@given(
    st.lists(
        st.tuples(st.sampled_from([P, Q]), st.lists(st.integers(-3, 3), max_size=2)),
        max_size=20,
    ),
    st.randoms(),
)
def test_record_does_not_depend_on_call_order(pairs, rnd):
    # A deterministic callee: the result only depends on the callee and the args.
    calls = [call(c, a, value=hash((c, *a)) % 100) for c, a in pairs]
    shuffled = calls[:]
    rnd.shuffle(shuffled)
    summary = {"return": {"kind": "void"}, "outcomes": ["ok", "divide by zero"]}

    def rec(cs):
        return make_record(
            revision="r", code_hash="h", summary=summary, fuzz={"runs": [], "calls": cs}
        )

    assert json.dumps(rec(calls), sort_keys=True) == json.dumps(
        rec(shuffled), sort_keys=True
    )
    assert len(rec(calls)["fuzz"]["calls"]) == len({(c, tuple(a)) for c, a in pairs})


def test_record_without_fuzzing():
    rec = make_record(
        revision="r",
        code_hash="h",
        summary={"return": {"kind": "void"}, "outcomes": ["ok"]},
        fuzz=None,
    )
    assert rec["fuzz"] is None
