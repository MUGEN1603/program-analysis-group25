"""Controlled scalar runner for Listing 1. Offsets are instruction indices."""

import json
from dataclasses import asdict, replace
from pathlib import Path
from unittest.mock import Mock, call

import pytest
from recorded_calls import LeafReturn, RecordedCall, ScalarTrial, check_leaf_edit

CALLER = "ListingOne.caller:(I)I"
HELPER = "ListingOne.helper:(I)I"


def run_helper(revision, method, arguments):
    assert method == HELPER
    (x,) = arguments
    if revision == "equivalent":
        # javac emits an extra iconst_1 and reverses the branch. Positive
        # arguments skip the goto, so the reached path still takes five steps.
        return LeafReturn(1 if x < 1 else 5, steps=6 if x < 1 else 5)
    positive, nonpositive = {"Rev0": (5, 1), "Rev1": (1, 5), "Rev2": (2, 5)}[revision]
    value = positive if x > 0 else nonpositive
    return LeafReturn(value, steps=5 if x > 0 else 4)


def run_caller(revision, x):
    """Emit the events of the fixture, independently of the replay decision."""
    calls = []
    if x <= 0:
        path = (0, 1, 2, 3)
        result = 0
    else:
        path = (0, 1, 4, 5, 6, 7, 8, 9)
        args = (x,)
        returned = run_helper(revision, HELPER, args)
        calls.append(RecordedCall(6, HELPER, args, returned))
        try:
            result = 10 // (returned.value - 1)
            path += (10,)
        except ZeroDivisionError:
            result = "divide by zero"
    return ScalarTrial(revision, CALLER, (x,), result, path, tuple(calls))


@pytest.mark.parametrize(
    "revision,x,expected",
    [
        ("Rev0", 1, 2),
        ("Rev1", 1, "divide by zero"),
        ("Rev2", 1, 10),
        ("Rev0", 0, 0),
        ("Rev1", 0, 0),
        ("Rev2", 0, 0),
    ],
)
def test_listing_one(revision, x, expected):
    assert run_caller(revision, x).outcome == expected


@pytest.mark.parametrize("x", [-(2**31), -1, 0, 1, 2, 2**31 - 1])
def test_equivalent_edit_matches_fresh_execution(x):
    saved = run_caller("Rev0", x)
    decision = check_leaf_edit(saved, "equivalent", HELPER, run_helper)
    assert decision.action == "reuse"
    assert replace(saved, revision="equivalent") == run_caller("equivalent", x)


def test_changed_return_requires_rerun_and_preserves_witness():
    saved = run_caller("Rev0", 1)
    assert saved.calls == (RecordedCall(6, HELPER, (1,), LeafReturn(5, 5)),)
    replay = Mock(wraps=run_helper)
    decision = check_leaf_edit(saved, "Rev1", HELPER, replay)
    assert replay.call_args_list == [
        call("Rev0", HELPER, (1,)),
        call("Rev1", HELPER, (1,)),
    ]
    assert decision.action == "rerun"
    assert decision.call_index == 0
    assert run_caller("Rev1", *saved.arguments).outcome == "divide by zero"


def test_replay_uses_actual_arguments_in_order():
    # An unchanged two-argument caller invokes the same leaf twice.
    entry_args = [95, 10]
    stack_args = [10]
    first = RecordedCall(2, HELPER, stack_args, LeafReturn(5, 5))
    stack_args[0] = 95
    second = RecordedCall(5, HELPER, stack_args, LeafReturn(5, 5))
    trial = ScalarTrial(
        "Rev0",
        "Pair.caller:(II)I",
        entry_args,
        5,
        (0, 1, 2, 3, 4, 5, 6),
        (first, second),
    )
    entry_args.clear()
    assert trial.arguments == (95, 10)
    replay = Mock(wraps=run_helper)
    assert check_leaf_edit(trial, "equivalent", HELPER, replay).action == "reuse"
    assert replay.call_args_list == [
        call("Rev0", HELPER, (10,)),
        call("equivalent", HELPER, (10,)),
        call("Rev0", HELPER, (95,)),
        call("equivalent", HELPER, (95,)),
    ]


def test_skipped_call_and_unavailable_evidence():
    trial = run_caller("Rev0", 0)
    replay = Mock(side_effect=AssertionError("no helper call to replay"))
    assert trial.calls == ()
    assert check_leaf_edit(trial, "Rev1", HELPER, replay).action == "reuse"
    for incomplete in [None, replace(trial, calls=None), replace(trial, outcome=None)]:
        assert check_leaf_edit(incomplete, "Rev1", HELPER, replay).action == "rerun"


@pytest.mark.parametrize(
    "old,new",
    [
        (LeafReturn(1, 5), LeafReturn(1, 5)),  # stale saved value
        (LeafReturn(5, 4), LeafReturn(5, 4)),  # stale saved cost
        (LeafReturn(5, 5), LeafReturn(5, 6)),  # potentially different root cutoff
        (None, LeafReturn(5, 5)),
        (LeafReturn(5, 5), None),  # e.g. new descendant or incomplete replay
    ],
)
def test_unusable_or_changed_evidence_requires_rerun(old, new):
    saved = run_caller("Rev0", 1)
    replay = Mock(side_effect=[old, new])
    assert check_leaf_edit(saved, "next", HELPER, replay).action == "rerun"


def test_changed_entry_requires_fresh_trial_even_without_calls():
    saved = run_caller("Rev0", 0)
    assert check_leaf_edit(saved, "Rev1", CALLER, run_helper).action == "rerun"


def test_unreached_overload_requires_no_replay():
    trial = run_caller("Rev0", 1)
    replay = Mock(side_effect=AssertionError("wrong method descriptor"))
    decision = check_leaf_edit(trial, "next", "ListingOne.helper:(II)I", replay)
    assert decision.action == "reuse"
    replay.assert_not_called()


def test_later_call_can_invalidate_a_trial():
    saved = run_caller("Rev0", 1)
    (first,) = saved.calls
    # The same site in a loop reaches 1, then 2. Only the latter changes.
    saved = ScalarTrial(
        "Rev0",
        "Loop.caller:(I)I",
        (1,),
        5,
        (0, 1, 2, 1, 2, 3),
        (replace(first, site=2), replace(first, site=2, arguments=(2,))),
    )

    def replay(revision, method, args):
        if revision == "edited" and args == (2,):
            return LeafReturn(1, 5)
        return run_helper("Rev0", method, args)

    decision = check_leaf_edit(saved, "edited", HELPER, replay)
    assert (decision.action, decision.call_index) == ("rerun", 1)


def test_one_extra_instruction_exhausts_the_callers_budget():
    saved = run_caller("Rev0", 1)
    (old,) = saved.calls
    new = replace(old.returned, steps=old.returned.steps + 1)
    limit = len(saved.entry_path) + old.returned.steps
    assert len(saved.entry_path) + new.steps > limit
    replay = Mock(side_effect=[old.returned, new])
    assert check_leaf_edit(saved, "longer", HELPER, replay).action == "rerun"
    cutoff = replace(saved, outcome="step limit reached")
    assert check_leaf_edit(cutoff, "next", HELPER, replay).action == "rerun"
    assert replay.call_count == 2


@pytest.mark.parametrize("bad", [True, -(2**31) - 1, 2**31, [10], None])
def test_only_jvm_ints_can_be_recorded_as_leaf_values(bad):
    with pytest.raises(ValueError):
        LeafReturn(bad, 1)
    with pytest.raises(ValueError):
        RecordedCall(6, HELPER, (bad,), LeafReturn(5, 5))


def test_serialized_handoff_matches_execution_and_replay():
    saved = run_caller("Rev0", 1)
    decision = check_leaf_edit(saved, "Rev1", HELPER, run_helper)
    example = Path(__file__).parent / "fixtures" / "listing_one_replay.json"
    expected = json.loads(example.read_text())
    actual = {
        "schema": "scalar-leaf-trial-v1",
        "runner": "controlled-listing-one",
        "trial": asdict(saved),
        "edited_leaf": HELPER,
        "new_revision": "Rev1",
        "decision": asdict(decision),
    }
    assert json.loads(json.dumps(actual)) == expected

    record = expected["trial"]
    calls = [
        RecordedCall(**{**event, "returned": LeafReturn(**event["returned"])})
        for event in record["calls"]
    ]
    restored = ScalarTrial(**{**record, "calls": calls})
    assert restored == saved
    replayed = check_leaf_edit(
        restored, expected["new_revision"], expected["edited_leaf"], run_helper
    )
    assert asdict(replayed) == expected["decision"]
