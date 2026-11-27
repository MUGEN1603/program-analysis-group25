import json
from dataclasses import asdict, replace

import pytest
from campaign import SCHEMA, Campaign, Config, Trial, engine_identity, run_campaign
from conftest import (
    CLASS_FILE,
    COUNT,
    ITEMS,
    LAST,
    PAGINATION,
    PREFIX,
    ROOT,
    SIZE,
    make_snapshot,
)
from dynamic import execute_scalar

import jvm


def scripted(inputs, invocations):
    # Controlled test policy. Both old and cold runs execute every specified input.
    def run(view, entry, config):
        invocations.append((view.identity, entry))
        seen = set()
        trials = []
        for ordinal, args in enumerate(inputs):
            result = execute_scalar(
                view.bytecode,
                jvm.AbsMethodID.decode(view.physical[entry]),
                args,
                config.limit,
            )
            new = set(result.entry_path) - seen
            seen.update(new)
            trials.append(Trial(ordinal, None, tuple(sorted(new)), result))
        return Campaign(
            entry, view.identity, SCHEMA, engine_identity(), config, tuple(trials)
        )

    return run


@pytest.mark.parametrize(
    "inputs,action,values",
    [
        ([(95, 10), (95, 0)], "rerun", [10, 9]),
        ([(95, 10), (95, 20)], "reuse", [10, 5]),
    ],
)
def test_all_trials_decide_one_campaign(
    pagination, inputs, action, values, record_property
):
    from hybrid import update

    old, new = pagination
    config = Config(31, len(inputs), 200)
    invoked = []
    runner = scripted(inputs, invoked)
    saved = {COUNT: runner(old, COUNT, config)}
    result = update(old, new, saved, {COUNT}, config, "behaviour", runner=runner)
    decision = result.decisions[COUNT]
    assert decision.action == action
    assert decision.complete and len(decision.replays) == 4
    assert [r.arguments for r in decision.replays] == [
        (args[1],) for args in inputs for _ in range(2)
    ]
    assert len(invoked) == (2 if action == "rerun" else 1)
    assert [t.execution.outcome for t in result.records[COUNT].trials] == values
    fresh = runner(new, COUNT, config)
    assert result.records[COUNT] == fresh
    record_property(
        "page_count_campaign",
        json.dumps(
            {
                "policy": "scripted two-input validation",
                "entry": COUNT,
                "inputs": inputs,
                "old_outcomes": [t.execution.outcome for t in saved[COUNT].trials],
                "cold_outcomes": [t.execution.outcome for t in fresh.trials],
                "matches_fresh": result.records[COUNT] == fresh,
                "decision": asdict(decision),
            }
        ),
    )
    if action == "rerun":
        assert decision.trial == 1 and decision.call == 0
        assert "10 to 11" in decision.reason


def test_graph_schedules_once_cold_missing_and_eviction(pagination):
    from hybrid import update

    old, new = pagination
    config = Config()
    other = PREFIX + "gcd:(II)I"
    eligible = PAGINATION | {other}
    saved = {k: run_campaign(old, k, config) for k in eligible}
    seen = []

    def run(view, key, config):
        seen.append(key)
        return run_campaign(view, key, config)

    result = update(old, new, saved, eligible, config, "graph", runner=run)
    assert seen == sorted(PAGINATION)
    assert result.records == update(None, new, {}, eligible, config, "full").records
    seen.clear()
    update(new, new, result.records, eligible, config, "graph", runner=run)
    assert not seen
    del saved[other]
    saved["removed"] = saved[COUNT]
    result = update(old, old, saved, eligible, config, "behaviour", runner=run)
    assert seen == [other] and "removed" not in result.records
    assert result.evicted == ["removed"]


@pytest.mark.parametrize(
    "bad", ["schema", "engine", "revision", "config", "entry", "truncated", "stale"]
)
def test_incompatible_or_stale_records_rerun(pagination, bad):
    from hybrid import update

    old, new = pagination
    config = Config(17, 1, 200)
    runner = scripted([(95, 10)], [])
    saved = runner(old, COUNT, config)
    if bad == "truncated":
        saved = replace(saved, trials=())
    elif bad == "stale":
        (t,) = saved.trials
        (c,) = t.execution.calls
        saved = replace(
            saved,
            trials=(
                replace(
                    t, execution=replace(t.execution, calls=(replace(c, outcome=123),))
                ),
            ),
        )
    else:
        saved = replace(
            saved, **{bad: {"config": Config(), "schema": -1}.get(bad, "wrong")}
        )
    result = update(
        old, new, {COUNT: saved}, {COUNT}, config, "behaviour", runner=runner
    )
    assert result.decisions[COUNT].action == "rerun"
    assert result.records[COUNT] == runner(new, COUNT, config)


def test_removed_method_and_edge_use_old_graph(tmp_path):
    from hybrid import update

    raw = json.loads((ROOT / CLASS_FILE).read_text())
    old = make_snapshot(tmp_path, "old", raw)
    raw["methods"] = [m for m in raw["methods"] if m["name"] != "pageSizeRev0"]
    count = next(m for m in raw["methods"] if m["name"] == "pageCountRev0")
    count["code"]["bytecode"] = [
        {"offset": 0, "opr": "push", "value": {"type": "integer", "value": 7}},
        {"offset": 1, "opr": "return", "type": "int"},
    ]
    new = make_snapshot(tmp_path, "new", raw)
    config = Config()
    saved = update(None, old, {}, PAGINATION, config, "full").records
    result = update(old, new, saved, PAGINATION - {SIZE}, config, "graph")
    assert set(result.affected) == PAGINATION
    assert (
        set(result.evicted) == {SIZE, ITEMS, LAST}
        and result.decisions[COUNT].action == "rerun"
    )
    assert (
        result.decisions[ITEMS].action == result.decisions[LAST].action == "unsupported"
    )


def test_two_edits_refresh_dependencies(tmp_path):
    from hybrid import update

    raw = json.loads((ROOT / CLASS_FILE).read_text())
    old = make_snapshot(tmp_path, "zero", raw)
    methods = {m["name"]: m for m in raw["methods"]}
    call = next(
        op for op in methods["lcmRev0"]["code"]["bytecode"] if op["opr"] == "invoke"
    )
    code = methods["pageSizeRev0"]["code"]
    code["bytecode"] = [
        {"offset": i, "opr": "load", "index": 0, "type": "int"} for i in (0, 1)
    ] + [{**call, "offset": 2}, {"offset": 5, "opr": "return", "type": "int"}]
    first = make_snapshot(tmp_path, "one", raw)
    methods["gcdRev0"]["code"]["bytecode"] = [
        {"offset": 0, "opr": "push", "value": {"type": "integer", "value": 5}},
        {"offset": 1, "opr": "return", "type": "int"},
    ]
    second = make_snapshot(tmp_path, "two", raw)
    config = Config(10, 1, 200)
    runner = scripted([(95, 10)], [])
    saved = runner(old, COUNT, config)
    one = update(
        old, first, {COUNT: saved}, {COUNT}, config, "behaviour", runner=runner
    )
    assert one.decisions[COUNT].action == "rerun"
    trial = one.records[COUNT].trials[0]
    assert trial.execution.outcome == 10 and trial.execution.calls[-1].arguments == (
        10,
        0,
    )
    two = update(
        first, second, one.records, {COUNT}, config, "behaviour", runner=runner
    )
    assert two.decisions[COUNT].action == "rerun"
    assert two.records[COUNT] == runner(second, COUNT, config)
    assert two.records[COUNT].trials[0].execution.outcome == 19


@pytest.mark.parametrize("mode", ["cost", "exception", "cutoff"])
def test_scalar_reruns_on_changed_cost_or_inconclusive_observation(tmp_path, mode):
    raw = json.loads((ROOT / CLASS_FILE).read_text())
    old = make_snapshot(tmp_path, "old-cost", raw)
    leaf = next(m for m in raw["methods"] if m["name"] == "pageSizeRev0")
    ops = leaf["code"]["bytecode"]
    # Add a goto on the reached path. Values and entry coverage in pageCount agree.
    if mode == "cost":
        end = dict(ops[-1], offset=ops[-1]["offset"] + 1)
        ops[-1] = {"offset": ops[-1]["offset"], "opr": "goto", "target": len(ops)}
        ops.append(end)
    else:
        ops[2]["value"]["value"] = 11
    new = make_snapshot(tmp_path, "new-cost", raw)
    args = (-1, 10) if mode == "exception" else (95, 10)
    cfg = Config(19, 1, 10 if mode == "cutoff" else 200)
    run = scripted([args], [])
    saved = {COUNT: run(old, COUNT, cfg)}
    from hybrid import update

    result = update(old, new, saved, {COUNT}, cfg, "behaviour", runner=run)
    assert result.decisions[COUNT].action == "rerun"
    assert result.decisions[COUNT].complete == (mode != "cutoff")
    assert result.records[COUNT] == run(new, COUNT, cfg)
    if mode == "cost":
        assert "cost changed" in result.decisions[COUNT].reason


def test_repeated_calls_use_the_second_distinct_operand(tmp_path):
    import copy

    from hybrid import update

    raw = json.loads((ROOT / CLASS_FILE).read_text())
    count = next(m for m in raw["methods"] if m["name"] == "pageCountRev0")
    leaf_call = copy.deepcopy(count["code"]["bytecode"][9])
    count["code"]["bytecode"] = [
        dict(op, offset=i)
        for i, op in enumerate(
            [
                {"opr": "load", "index": 0, "type": "int"},
                leaf_call,
                {"opr": "load", "index": 1, "type": "int"},
                leaf_call,
                {"opr": "binary", "type": "int", "operant": "add"},
                {"opr": "return", "type": "int"},
            ]
        )
    ]
    old = make_snapshot(tmp_path, "repeated-before", raw)
    leaf = next(m for m in raw["methods"] if m["name"] == "pageSizeRev0")
    leaf["code"]["bytecode"][2]["value"]["value"] = 11
    new = make_snapshot(tmp_path, "repeated-after", raw)
    run = scripted([(10, 0)], [])
    cfg = Config(3, 1, 200)
    result = update(
        old, new, {COUNT: run(old, COUNT, cfg)}, {COUNT}, cfg, "behaviour", runner=run
    )
    decision = result.decisions[COUNT]
    assert (decision.action, decision.call) == ("rerun", 1)
    assert [r.arguments for r in decision.replays] == [(10,), (10,), (0,), (0,)]
    assert result.records[COUNT] == run(new, COUNT, cfg)


def test_unrelated_array_allocation_limit_preserves_identical_physical_diagnostic(
    pagination,
):
    from hybrid import update

    old, new = pagination
    key = PREFIX + "makeBuckets:(I)[I"
    cfg = Config(51, 5, 200)
    saved = run_campaign(old, key, cfg)
    assert saved.trials[-1].execution.outcome == "unsupported"
    result = update(old, new, {key: saved}, {key}, cfg, "graph")
    assert result.decisions[key].action == "reuse"
    assert result.records[key] == run_campaign(new, key, cfg)
