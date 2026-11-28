import json
import os
import subprocess
import sys
from pathlib import Path

import pytest
from campaign import Config
from conftest import CLASS_FILE, COUNT, PAGINATION, ROOT, SIZE
from hybrid import update


def test_pagination_uses_active_checkout(tmp_path, monkeypatch):
    from campaign_experiment import pagination_folders

    raw = json.loads((ROOT / CLASS_FILE).read_text())
    raw["methods"] = [m for m in raw["methods"] if m["name"] == "pageSizeRev0"]
    source = tmp_path / CLASS_FILE
    source.parent.mkdir(parents=True)
    source.write_text(json.dumps(raw))
    monkeypatch.chdir(tmp_path)

    before, _ = pagination_folders(tmp_path)
    assert json.loads((before / source.name).read_text()) == raw


def test_pagination_report_includes_cold_reference_and_trace():
    report = json.loads(
        subprocess.check_output(
            [
                sys.executable,
                "-m",
                "campaign_experiment",
                "pagination",
                "--attempts",
                "12",
                "--traces",
            ],
            cwd=ROOT,
            text=True,
        )
    )
    assert report["edit"] == "pagination-default-10-to-11"
    assert report["changes"] == {"added": [], "modified": [SIZE], "removed": []}
    assert set(report["affected"]) == PAGINATION
    for mode in ("graph", "behaviour"):
        row = report["modes"][mode]
        assert row["mismatches"] == [] and row["elapsed_ns"] > 0
    behaviour = report["modes"]["behaviour"]
    assert behaviour["decisions"][COUNT]["action"] == "rerun"
    assert behaviour["counts"]["leaf_executions"] >= 2
    trial = report["campaigns"][COUNT]["trials"][5]
    assert trial["parent"] < 5


def test_real_listing_static_and_dynamic_integration():
    folder = ROOT / "solutions/dynamic/tests/fixtures/listing_one"
    env = dict(
        os.environ,
        PYTHONPATH=os.environ["PYTHONPATH"]
        + os.pathsep
        + str(ROOT / "solutions/incremental/src"),
    )

    def compare(old, new):
        return json.loads(
            subprocess.check_output(
                [
                    sys.executable,
                    "-m",
                    "campaign_experiment",
                    "compare",
                    str(folder),
                    str(folder),
                    "--before-revision",
                    str(old),
                    "--after-revision",
                    str(new),
                    "--entry",
                    "ListingOne.caller:(I)I",
                    "--entry",
                    "ListingOne.helper:(I)I",
                    "--policy",
                    "potential",
                ],
                cwd=ROOT,
                env=env,
                text=True,
            )
        )

    first, second = compare(0, 1), compare(1, 2)
    caller, helper = "ListingOne.caller:(I)I", "ListingOne.helper:(I)I"
    assert first["static"]["old"][helper] == first["static"]["new"][helper]
    assert first["static"]["new"][helper]["returns"]["interval"] == [1, 5]
    assert second["static"]["new"][helper]["returns"]["interval"] == [2, 5]
    assert (
        first["modes"]["behaviour"]["decisions"][caller]["reason"]
        == "Missing or incompatible campaign"
    )
    assert first["outcomes"][caller]["divide by zero"] == "confirmed"
    assert second["outcomes"][caller]["divide by zero"] == "impossible"
    assert second["modes"]["behaviour"]["counts"]["campaigns_rerun"] == 0
    assert not first["discrepancies"] and not second["discrepancies"]


def test_unknown_and_discrepancies(pagination):
    from campaign_experiment import classify

    before, _ = pagination
    records = update(None, before, {}, {COUNT}, Config(), "full").records
    status, conflicts = classify({COUNT: None}, records)
    assert status[COUNT]["divide by zero"] == "unknown"
    assert status[COUNT]["assertion error"] == "confirmed"
    assert not conflicts
    status, conflicts = classify({COUNT: {"outcomes": ["ok"]}}, records)
    assert conflicts == [{"entry": COUNT, "error": "assertion error", "trial": 2}]


def test_sign_product_excludes_zero_inside_straddling_interval():
    # Exercise the team's incremental abstraction in isolation from static.py
    # in the starter solution.
    program = """
from abstractions import SignInterval, Interval
import jvm
from jvm.state import StackInt
one = SignInterval.abstract([StackInt(1)])
zero = SignInterval.abstract([StackInt(0)])
span = SignInterval.abstract([StackInt(-3), StackInt(0), StackInt(5)])
divisor = span.narrow(zero,jvm.CmpOpr.Ne,True)
assert divisor.interval.low() < 0 < divisor.interval.high()
assert StackInt(0) in divisor.interval and StackInt(0) not in divisor
assert 'divide by zero' not in one.arithmetic(divisor,jvm.BinaryOpr.Div)[1]
"""
    subprocess.run(
        [sys.executable, "-c", program],
        check=True,
        env=dict(
            os.environ,
            PYTHONPATH=os.pathsep.join(
                map(str, [ROOT / "src", ROOT / "solutions/incremental/src"])
            ),
        ),
    )


def test_storage_round_trip_preserves_evidence_across_updates(pagination):
    from campaign_io import decode_records, encode_records

    old, new = pagination
    config = Config()
    original = update(None, old, {}, PAGINATION, config, "full").records
    decoded = decode_records(encode_records(original))
    assert decoded == original
    result = update(old, new, decoded, PAGINATION, config, "behaviour")
    assert result == update(old, new, original, PAGINATION, config, "behaviour")
    refreshed = decode_records(encode_records(result.records))
    assert (
        update(new, new, refreshed, PAGINATION, config, "graph").records
        == result.records
    )
    payload = json.loads(encode_records(original))
    payload[SIZE]["schema"] = -1
    del payload[COUNT]["trials"]
    recovered = decode_records(json.dumps(payload))
    assert set(recovered) == PAGINATION - {SIZE, COUNT}


def test_cli_rejects_unknown_selected_entry(tmp_path):
    folder = ROOT / "solutions/dynamic/tests/fixtures/listing_one"
    cmd = [
        sys.executable,
        "-m",
        "campaign_experiment",
        "compare",
        str(folder),
        str(folder),
        "--entry",
        "Typo.nope:()V",
    ]
    result = subprocess.run(cmd, capture_output=True, text=True, check=False)
    assert result.returncode != 0 and "Unknown selected" in result.stderr


def test_boundary_restructure_reuses_reached_page_count_campaign():
    report = json.loads(
        subprocess.check_output(
            [
                sys.executable,
                "-m",
                "campaign_experiment",
                "pagination",
                "--edit",
                "boundary",
                "--attempts",
                "2",
            ],
            cwd=ROOT,
            text=True,
        )
    )
    assert report["edit"] == "pagination-equivalent-upper-bound"
    assert report["modes"]["behaviour"]["mismatches"] == []
    decision = report["modes"]["behaviour"]["decisions"][COUNT]
    assert decision["action"] == "reuse" and len(decision["replays"]) == 4
    assert report["modes"]["graph"]["counts"]["campaigns_rerun"] == 4


def test_exported_trace_bundle_can_be_loaded_for_the_next_edit():
    from campaign_io import decode_records

    report = json.loads(
        subprocess.check_output(
            [
                sys.executable,
                "-m",
                "campaign_experiment",
                "pagination",
                "--attempts",
                "7",
                "--traces",
            ],
            cwd=ROOT,
            text=True,
        )
    )
    for field in ("old_campaigns", "campaigns"):
        records = decode_records(json.dumps(report[field]))
        assert set(records) == set(report["selected"])
        assert any(
            len(t.execution.calls) > 1 for r in records.values() for t in r.trials
        )
        assert any(t.execution.calls == () for r in records.values() for t in r.trials)


def test_all_twenty_methods_use_matching_nullable_input_domains():
    env = dict(
        os.environ,
        PYTHONPATH=os.environ["PYTHONPATH"]
        + os.pathsep
        + str(ROOT / "solutions/incremental/src"),
    )
    report = json.loads(
        subprocess.check_output(
            [
                sys.executable,
                "-m",
                "campaign_experiment",
                "pagination",
                "--policy",
                "potential",
                "--all-team-entries",
            ],
            env=env,
            cwd=ROOT,
            text=True,
        )
    )
    assert len(report["selected"]) == 20
    assert not report["discrepancies"]
    for method in ("lcmOf:([I)I", "prefixSums:([I)[I", "rangeSum:([III)I"):
        key = "jpamb.cases.Incremental." + method
        assert "null pointer" in report["static"]["new"][key]["outcomes"]
        assert report["outcomes"][key]["null pointer"] == "confirmed"
    assert not any(mode["mismatches"] for mode in report["modes"].values())


def test_static_cache_respects_the_callers_abstract_context(tmp_path, monkeypatch):
    import campaign_experiment as experiment

    monkeypatch.syspath_prepend(str(ROOT / "solutions/incremental/src"))
    raw = json.loads(
        (
            ROOT / "solutions/dynamic/tests/fixtures/listing_one/ListingOne.json"
        ).read_text()
    )
    # Keep a real call edge, but make the early return unconditional at runtime.
    caller = next(m for m in raw["methods"] if m["name"] == "callerRev0")
    caller["code"]["bytecode"][0] = {
        "opr": "push",
        "value": {"type": "integer", "value": 0},
        "offset": 0,
    }
    before = tmp_path / "before"
    after = tmp_path / "after"
    for folder in (before, after):
        folder.mkdir()
    (before / "ListingOne.json").write_text(json.dumps(raw))
    helper = next(m for m in raw["methods"] if m["name"] == "helperRev0")
    helper["code"]["bytecode"][2]["value"]["value"] = 9
    (after / "ListingOne.json").write_text(json.dumps(raw))
    entries = {"ListingOne.caller:(I)I", "ListingOne.helper:(I)I"}
    report = experiment.compare(
        before,
        after,
        0,
        0,
        entries,
        Config(),
        "potential",
        "unreached",
        False,
        tmp_path,
    )
    assert all(not mode["mismatches"] for mode in report["modes"].values())
    assert report["modes"]["graph"]["static_entries_requested"] == 2
    assert report["modes"]["behaviour"]["static_entries_requested"] == 1
    assert report["modes"]["behaviour"]["static_reused"] == ["ListingOne.caller:(I)I"]


def test_persistent_campaigns_survive_two_processes_and_a_damaged_record(tmp_path):
    folder = ROOT / "solutions/dynamic/tests/fixtures/listing_one"
    store = tmp_path / "campaigns"

    def compare(old, new):
        command = [
            sys.executable,
            "-m",
            "campaign_experiment",
            "compare",
            str(folder),
            str(folder),
            "--before-revision",
            str(old),
            "--after-revision",
            str(new),
            "--entry",
            "ListingOne.caller:(I)I",
            "--entry",
            "ListingOne.outer:(I)I",
            "--campaign-store",
            str(store),
            "--traces",
        ]
        return json.loads(subprocess.check_output(command, cwd=ROOT))

    first = compare(0, 1)
    second = compare(1, 2)
    assert first["old_campaigns_loaded"] == []
    assert second["old_campaigns_loaded"] == second["selected"]
    assert first["campaigns"] == second["old_campaigns"]
    assert all(not mode["mismatches"] for mode in second["modes"].values())

    # A damaged entry is a miss. Preserve valid siblings in the same checkpoint.
    for file in store.glob("*.json"):
        records = json.loads(file.read_text())
        if records == first["campaigns"]:
            records[second["selected"][0]]["checksum"] = "damaged"
            file.write_text(json.dumps(records))
            break
    else:
        raise AssertionError("Missing Rev1 campaign checkpoint")
    recovered = compare(1, 2)
    assert recovered["old_campaigns_loaded"] == second["selected"][1:]
    assert recovered["campaigns"] == second["campaigns"]


@pytest.mark.parametrize("moved", ["old", "new"])
def test_compare_rejects_a_snapshot_that_moves_between_modes(
    tmp_path, monkeypatch, moved
):
    import campaign_experiment as experiment
    from campaign_io import DirectoryCampaignStore

    before, after = experiment.pagination_folders(tmp_path)
    target, replacement = (before, after) if moved == "old" else (after, before)
    load = experiment.Snapshot.load
    calls = 0

    def reload(path, revision):
        nonlocal calls
        if path == target:
            calls += 1
            if calls == 2:
                return load(replacement, revision)
        return load(path, revision)

    monkeypatch.setattr(experiment.Snapshot, "load", reload)
    store = DirectoryCampaignStore(tmp_path / "campaigns")
    with pytest.raises(ValueError, match="snapshot changed"):
        experiment.compare(
            before,
            after,
            0,
            0,
            {COUNT},
            Config(),
            "all",
            "moving",
            False,
            tmp_path,
            store=store,
        )
    assert not list(store.folder.glob("*.json"))


def test_team_store_preserves_campaigns_across_listing_edits(tmp_path, monkeypatch):
    inc = str(ROOT / "solutions/incremental/src")
    monkeypatch.syspath_prepend(inc)
    monkeypatch.setenv(
        "PYTHONPATH", inc + os.pathsep + os.environ.get("PYTHONPATH", "")
    )
    from store import Store
    from values import value_from_json

    folder = ROOT / "solutions/dynamic/tests/fixtures/listing_one"
    caller = "ListingOne.caller:(I)I"
    outer = "ListingOne.outer:(I)I"
    helper = "ListingOne.helper:(I)I"

    def run(old, new):
        return json.loads(
            subprocess.check_output(
                [
                    sys.executable,
                    "-m",
                    "campaign_experiment",
                    "compare",
                    str(folder),
                    str(folder),
                    "--before-revision",
                    str(old),
                    "--after-revision",
                    str(new),
                    "--policy",
                    "potential",
                    "--entry",
                    caller,
                    "--entry",
                    outer,
                    "--entry",
                    helper,
                    "--team-store",
                    str(tmp_path),
                    "--traces",
                ],
                cwd=ROOT,
            )
        )

    first = run(0, 1)
    second = run(1, 2)
    assert second["old_campaigns_loaded"] == sorted(first["campaigns"])
    assert first["campaigns"] == second["old_campaigns"]
    assert all(not row["mismatches"] for row in second["modes"].values())
    store = Store(Path(first["team_checkpoint"]))
    record = store.get(caller)
    assert record["status"]["divide by zero"] == "confirmed"
    assert value_from_json(record["summary"]["return"]) is not None
    assert record["fuzz"]["campaign"] == first["campaigns"][caller]
    assert record["fuzz"]["campaign"]["trials"][0]["execution"]["calls"] == []


def test_potential_policy_covers_negative_array_allocation_and_isnot_null_check(
    tmp_path, monkeypatch
):
    import campaign_experiment as experiment

    monkeypatch.syspath_prepend(str(ROOT / "solutions/incremental/src"))
    raw = json.loads((ROOT / CLASS_FILE).read_text())
    template = next(m for m in raw["methods"] if m["name"] == "makeBucketsRev0")
    alloc = {
        **template,
        "name": "allocRev0",
        "annotations": [],
        "code": {
            "max_locals": 1,
            "max_stack": 1,
            "exceptions": [],
            "bytecode": [
                {"offset": 0, "opr": "load", "type": "int", "index": 0},
                {"offset": 1, "opr": "newarray", "type": "int", "dim": 1},
                {"offset": 2, "opr": "return", "type": "ref"},
            ],
        },
    }
    raw["methods"].append(alloc)
    arr_param = next(m for m in raw["methods"] if m["name"] == "prefixSumsRev0")[
        "params"
    ]
    safe_len = {
        "name": "safeLenRev0",
        "access": ["public", "static"],
        "params": arr_param,
        "returns": {"type": "int"},
        "annotations": [],
        "exceptions": [],
        "code": {
            "max_locals": 1,
            "max_stack": 1,
            "exceptions": [],
            "bytecode": [
                {"offset": 0, "opr": "load", "type": "ref", "index": 0},
                {"offset": 1, "opr": "ifz", "condition": "isnot", "target": 4},
                {"offset": 2, "opr": "push", "value": {"type": "integer", "value": 0}},
                {"offset": 3, "opr": "return", "type": "int"},
                {"offset": 4, "opr": "load", "type": "ref", "index": 0},
                {"offset": 5, "opr": "arraylength"},
                {"offset": 6, "opr": "return", "type": "int"},
            ],
        },
    }
    raw["methods"].append(safe_len)
    folder = tmp_path / "snap"
    scratch_all = tmp_path / "all"
    scratch_pot = tmp_path / "pot"
    for d in (folder, scratch_all, scratch_pot):
        d.mkdir()
    (folder / "Incremental.json").write_text(json.dumps(raw))

    alloc_id = "jpamb.cases.Incremental.alloc:(I)[I"
    safe_id = "jpamb.cases.Incremental.safeLen:([I)I"
    entries = {alloc_id, safe_id}

    all_report = experiment.compare(
        folder, folder, 0, 0, entries, Config(), "all", "self", False, scratch_all
    )
    pot_report = experiment.compare(
        folder,
        folder,
        0,
        0,
        entries,
        Config(),
        "potential",
        "self",
        False,
        scratch_pot,
    )

    assert "negative array size" in pot_report["static"]["new"][alloc_id]["outcomes"]
    assert pot_report["static"]["new"][safe_id]["outcomes"] == ["ok"]
    assert pot_report["modes"]["full"]["counts"]["campaigns_rerun"] == 1
    assert pot_report["outcomes"][alloc_id]["negative array size"] == "confirmed"
    assert all_report["outcomes"][alloc_id]["negative array size"] == "confirmed"
    assert pot_report["outcomes"][safe_id]["null pointer"] == "impossible"
    assert not pot_report["discrepancies"] and not all_report["discrepancies"]
    assert all(not row["mismatches"] for row in pot_report["modes"].values())
