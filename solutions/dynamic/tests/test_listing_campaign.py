"""Executable JVM2JSON model of Listing 1 and an outer caller that passes x+1."""

import json
import subprocess
from pathlib import Path

import pytest
from campaign import Config
from campaign_snapshot import Snapshot
from conftest import make_snapshot
from dynamic import execute_scalar
from hybrid import update

import jvm

FIXTURES = Path(__file__).parent / "fixtures"


def listing(tmp_path, revision):
    return Snapshot.load(FIXTURES / "listing_one", revision)


CALLER = "ListingOne.caller:(I)I"
OUTER = "ListingOne.outer:(I)I"


@pytest.mark.parametrize("attempts", [1, 17])
def test_listing_two_revisions_and_outer_operands(tmp_path, attempts):
    views = [listing(tmp_path, rev) for rev in range(3)]
    methods = {CALLER, OUTER}
    config = Config(45, attempts, 200)
    saved = update(None, views[0], {}, methods, config, "full").records
    assert saved[CALLER].trials[0].execution.calls == ()
    assert saved[OUTER].trials[0].execution.calls[0].arguments == (1,)
    for rev in [1, 2]:
        next_run = update(
            views[rev - 1], views[rev], saved, methods, config, "behaviour"
        )
        assert (
            next_run.records
            == update(None, views[rev], {}, methods, config, "full").records
        )
        decision = next_run.decisions[CALLER]
        if attempts == 1:
            assert decision.action == "reuse" and decision.replays == ()
        else:
            assert decision.action == "rerun"
            assert (
                next_run.records[CALLER].trials[1].execution.outcome
                == ["divide by zero", 10][rev - 1]
            )
            if rev == 1:
                assert [r.outcome for r in decision.replays] == [5, 1]
                assert next_run.records[CALLER].witnesses["divide by zero"] == 1
        outer = next_run.decisions[OUTER]
        assert outer.action == "rerun" and outer.trial == 0
        assert [(r.method, r.arguments) for r in outer.replays] == [(CALLER, (1,))] * 2
        outcomes = [2, "divide by zero", 10]
        assert [r.outcome for r in outer.replays] == outcomes[rev - 1 : rev + 1]
        saved = next_run.records


def test_fresh_production_campaign_reuses_reached_agreeing_call(tmp_path):
    # Only the branch for nonpositive helper operands changes. Every reached
    # helper in caller has a positive operand. Use distinct physical Rev names.
    old = listing(tmp_path, 0)
    raw = json.loads((FIXTURES / "listing_one/ListingOne.json").read_text())
    method = next(m for m in raw["methods"] if m["name"] == "helperRev1")
    method["code"]["bytecode"][2]["value"]["value"] = 5
    method["code"]["bytecode"][4]["value"]["value"] = 3
    new = make_snapshot(tmp_path, "other", raw, 1)
    config = Config(45, 17, 200)
    saved = update(None, old, {}, {CALLER}, config, "full").records
    result = update(old, new, saved, {CALLER}, config, "behaviour")
    assert result.decisions[CALLER].action == "reuse"
    assert len(result.decisions[CALLER].replays) >= 2
    assert result.records == update(None, new, {}, {CALLER}, config, "full").records


def test_listing_matches_compiled_java(tmp_path):
    commands, observations = [], []
    for rev in range(3):
        view = listing(tmp_path, rev)
        for method in ("helper", "caller", "outer"):
            key = view.physical[f"ListingOne.{method}:(I)I"]
            for x in (-(2**31), -1, 0, 1, 2**31 - 1):
                commands.append(f"{method}Rev{rev}={x}")
                observation = execute_scalar(
                    view.bytecode, jvm.AbsMethodID.decode(key), (x,), 200
                )
                observations.append(str(observation.outcome))
    oracle = subprocess.check_output(
        ["java", str(FIXTURES / "ListingOne.java"), *commands], text=True
    )
    assert observations == oracle.splitlines()
