import copy
import json

import pytest
from conftest import CLASS_FILE, COUNT, PAGINATION, PREFIX, ROOT, SIZE, make_snapshot

from jpamb.revision import diff_methods


def test_real_graph_selects_exactly_four(pagination):
    from campaign_snapshot import affected_methods

    before, after = pagination
    changes = diff_methods(before.methods, after.methods)
    assert changes == {"added": [], "removed": [], "modified": [SIZE]}
    assert (
        affected_methods(changes["modified"], before.graph, after.graph) == PAGINATION
    )
    assert before.physical[COUNT] == PREFIX + "pageCountRev0:(II)I"
    assert not PAGINATION.intersection(before.unsupported)
    assert affected_methods([], before.graph, after.graph) == set()


def test_diamond_cycle_and_lost_edges():
    from campaign_snapshot import affected_methods

    old = {"a": ["b", "c"], "b": ["d"], "c": ["d"], "d": ["b"], "e": []}
    new = {"a": ["c"], "c": [], "d": [], "e": []}
    assert affected_methods({"d"}, old, new) == {"a", "b", "c", "d"}
    assert affected_methods({"b"}, old, new) == {"a", "b", "d", "c"}


def test_sparse_suffix_view_requires_complete_snapshot(tmp_path):
    raw = json.loads((ROOT / CLASS_FILE).read_text())
    leaf = copy.deepcopy(raw["methods"][1])
    leaf["name"] = "pageSizeRev1"
    raw["methods"].append(leaf)
    with pytest.raises(ValueError, match="ncomplete"):
        make_snapshot(tmp_path, "sparse", raw, 1)


@pytest.mark.parametrize("risk", ["dispatch", "external", "field", "initializer"])
def test_untracked_dependencies_mark_region_unsupported(tmp_path, risk):
    raw = json.loads((ROOT / CLASS_FILE).read_text())
    helper = next(m for m in raw["methods"] if m["name"] == "pageSizeRev0")
    if risk == "initializer":
        helper = next(m for m in raw["methods"] if m["name"] == "<clinit>")
    op = next(m for m in raw["methods"] if m["name"] == "pageCountRev0")["code"][
        "bytecode"
    ][9]
    op = copy.deepcopy(op)
    op["method"]["ref"]["name"] = "external/Unknown"
    if risk == "dispatch":
        op["access"] = "virtual"
    if risk == "field":
        op = {
            "opr": "put",
            "static": True,
            "field": {"class": raw["name"], "name": "state", "type": "int"},
        }
    helper["code"]["bytecode"].insert(0, op)
    view = make_snapshot(tmp_path, risk, raw)
    assert PAGINATION <= view.unsupported.keys()


def test_separate_sparse_revision_folders_need_explicit_removals(tmp_path):
    from campaign import Config
    from hybrid import update

    raw = json.loads((ROOT / CLASS_FILE).read_text())
    before = make_snapshot(tmp_path, "complete", raw, 0)
    leaf = copy.deepcopy(next(m for m in raw["methods"] if m["name"] == "pageSizeRev0"))
    leaf["name"] = "pageSizeRev1"
    raw["methods"] = [m for m in raw["methods"] if not m["name"].endswith("Rev0")] + [
        leaf
    ]
    after = make_snapshot(tmp_path, "incomplete", raw, 1)
    with pytest.raises(ValueError, match="removal"):
        update(before, after, {}, {SIZE}, Config(), "graph")
    removed = set(before.methods) - after.methods.keys()
    assert len(removed) == 19
    result = update(before, after, {}, {SIZE}, Config(), "graph", removed=removed)
    assert set(result.changes["removed"]) == removed


def test_real_recursive_graph_delta(tmp_path):
    from campaign_snapshot import affected_methods

    from jpamb.revision import diff_methods

    source = ROOT / "target/decompiled/jpamb/cases/Calls.json"
    raw = json.loads(source.read_text())
    before = make_snapshot(tmp_path, "old-calls", raw, None)
    cycle = next(m for m in raw["methods"] if m["name"] == "callsCallCycle")
    literal = next(op for op in cycle["code"]["bytecode"] if op["opr"] == "load")
    literal["index"] = 1
    after = make_snapshot(tmp_path, "new-calls", raw, None)
    change = diff_methods(before.methods, after.methods)
    closure = affected_methods(change["modified"], before.graph, after.graph)
    assert closure == {
        "jpamb.cases.Calls." + name + ":(II)I"
        for name in [
            "callsCallCycle",
            "callsCallCycleNext",
            "callsCallCycleFork",
            "callsCallCycleLoop",
            "callsCallChain",
        ]
    }


def test_overloaded_entries_resolve_by_descriptor(tmp_path):
    from campaign import Config, run_campaign

    raw = json.loads((ROOT / CLASS_FILE).read_text())
    overload = copy.deepcopy(
        next(m for m in raw["methods"] if m["name"] == "pageSizeRev0")
    )
    overload["params"] *= 2
    overload["code"]["max_locals"] = 2
    overload["code"]["bytecode"][2]["value"]["value"] = 37
    raw["methods"].insert(0, overload)
    view = make_snapshot(tmp_path, "overloads", raw)
    for key, value in [(SIZE, 10), (PREFIX + "pageSize:(II)I", 37)]:
        first = run_campaign(view, key, Config(attempts=1)).trials[0].execution
        assert first.entry == view.physical[key] and first.outcome == value
    assert view.graph[COUNT] == [SIZE]


def test_assertion_field_metadata_is_part_of_scope(tmp_path):
    raw = json.loads((ROOT / CLASS_FILE).read_text())
    raw["fields"].clear()
    view = make_snapshot(tmp_path, "broken-assertions", raw)
    assert PAGINATION <= view.unsupported.keys()
