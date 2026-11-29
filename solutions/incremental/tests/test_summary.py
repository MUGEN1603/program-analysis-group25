import json
import re
from pathlib import Path

import pytest
from campaign_snapshot import Snapshot, components
from static import summarize_component

import jvm

ROOT = Path(__file__).resolve().parents[3]
LISTING = ROOT / "solutions/dynamic/tests/fixtures/listing_one"
INCREMENTAL = ROOT / "target/decompiled/jpamb/cases/Incremental.json"


def summaries(view, roots):
    done = {}
    for component in components(view.graph, roots):
        ids = [jvm.AbsMethodID.decode(view.physical[m]) for m in component]
        result = summarize_component(
            view.bytecode, ids, lambda m: done[view.logical[m.encode()]]
        )
        done.update({m: result[i] for m, i in zip(component, ids)})
    return {m: s.value() for m, s in done.items()}


@pytest.mark.parametrize(
    "revision, helper, divides",
    [(0, [1, 5], True), (1, [1, 5], True), (2, [2, 5], False)],
)
def test_listing_summaries(revision, helper, divides):
    view = Snapshot.load(LISTING, revision)
    result = summaries(view, {"ListingOne.caller:(I)I"})
    assert result["ListingOne.helper:(I)I"]["returns"]["interval"] == helper
    outcomes = result["ListingOne.caller:(I)I"]["outcomes"]
    assert ("divide by zero" in outcomes) == divides


def test_components_put_callees_first():
    graph = {"a": ["b"], "b": ["c", "b"], "c": ["a"], "d": ["a"], "e": []}
    assert components(graph, {"d"}) == [["a", "b", "c"], ["d"]]


@pytest.fixture(scope="module")
def incremental(tmp_path_factory):
    folder = tmp_path_factory.mktemp("incremental")
    raw = json.loads(INCREMENTAL.read_text())
    raw["methods"] = [
        m for m in raw["methods"] if not re.search(r"Rev[1-9]\d*$", m["name"])
    ]
    (folder / "Incremental.json").write_text(json.dumps(raw))
    return Snapshot.load(folder, 0)


def test_recursive_method_has_a_summary(incremental):
    prefix = "jpamb.cases.Incremental."
    result = summaries(incremental, {prefix + "lcm:(II)I"})
    assert "ok" in result[prefix + "gcd:(II)I"]["outcomes"]
    assert "divide by zero" in result[prefix + "lcm:(II)I"]["outcomes"]


def test_summaries_allow_every_case(incremental):
    cases = {}
    for line in (ROOT / "target/stats/cases.txt").read_text().splitlines():
        method, case = line.split(None, 1)
        if ".Incremental." in method and "Rev0:" in method:
            cases.setdefault(method, set()).add(case.split("->")[1].strip())
    entries = {incremental.logical[m] for m in cases}
    result = summaries(incremental, entries)
    for method, outcomes in cases.items():
        assert outcomes <= set(result[incremental.logical[method]]["outcomes"]), method
