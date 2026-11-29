import json
import os
import subprocess
import sys

import pytest
from conftest import COUNT, ROOT, SIZE, rev0_class


def test_campaign_corpus_witness_and_global_budget(pagination):
    from campaign import Config, run_campaign

    view, _ = pagination
    campaign = run_campaign(view, COUNT, Config(seed=73, attempts=35, limit=200))
    assert len(campaign.trials) == 35
    assert [t.ordinal for t in campaign.trials] == list(range(35))
    seeds = [t.execution.arguments[0] for t in campaign.trials[:5]]
    assert seeds == [0, 1, -1, -(2**31), 2**31 - 1]
    seen = set()
    for trial in campaign.trials:
        if trial.ordinal >= 5:
            parent = campaign.trials[trial.parent]
            assert parent.ordinal < trial.ordinal and parent.new_coverage
        path = set(trial.execution.entry_path)
        assert trial.new_coverage == tuple(sorted(path - seen))
        seen.update(path)
    first = next(t for t in campaign.trials if t.execution.outcome == "assertion error")
    assert campaign.witnesses == {"assertion error": first.ordinal}
    assert campaign.complete
    stopped = run_campaign(view, SIZE, Config(73, 8, 0))
    assert not stopped.complete
    assert stopped.witnesses == {}
    assert all(t.execution.outcome == "step limit reached" for t in stopped.trials)


def test_cross_process_records_are_identical(tmp_path):
    folder = tmp_path / "classes"
    folder.mkdir()
    (folder / "Incremental.json").write_text(json.dumps(rev0_class()))

    def record(methods, hashseed):
        return subprocess.check_output(
            [
                sys.executable,
                "-m",
                "campaign_experiment",
                "fresh",
                str(folder),
                "--revision",
                "0",
                "--attempts",
                "31",
                "--seed",
                "91",
                "--limit",
                "150",
                *methods,
            ],
            env={**os.environ, "PYTHONHASHSEED": hashseed},
        )

    assert record([COUNT, SIZE], "1") == record([SIZE, COUNT], "987")


@pytest.mark.parametrize("bad", [(1, 0, 200), (True, 5, 200), (1, 2, -1)])
def test_invalid_configuration(bad):
    from campaign import Config

    with pytest.raises(ValueError):
        Config(*bad)


def test_cli_uses_campaign_and_reports_cutoff_as_inconclusive(monkeypatch, capsys):
    import dynamic
    from campaign import Config, run_campaign
    from campaign_snapshot import Snapshot

    view = Snapshot.load(ROOT / "target/decompiled")
    entry = SIZE.replace("pageSize:", "pageSizeRev0:")
    expected = run_campaign(view, entry, Config())
    monkeypatch.chdir(ROOT)
    monkeypatch.setattr(sys, "argv", ["dynamic-analysis", entry])
    dynamic.analyse()
    assert any(type(t.execution.outcome) is int for t in expected.trials)
    assert "ok;found" in capsys.readouterr().out


def test_boolean_and_void_against_jvm():
    from dynamic import execute_scalar
    from scalar_execution import ScalarBytecode

    import jpamb
    import jvm

    oracle = subprocess.check_output(
        [
            "java",
            "-ea",
            "-cp",
            str(ROOT / "target/classes"),
            str(ROOT / "solutions/dynamic/tests/fixtures/CalendarOracle.java"),
        ],
        text=True,
    ).splitlines()
    bc = ScalarBytecode(jpamb.Suite(ROOT), jpamb.Effect(None), revision="calendar")
    cases = [
        ("jpamb.cases.Calls.callsAssertIf:(Z)V", (flag,)) for flag in (False, True)
    ]
    for year in (1900, 2000, 2023, 2024):
        cases.append(("jpamb.cases.Incremental.isLeapRev0:(I)Z", (year,)))
        cases.extend(
            ("jpamb.cases.Incremental.checkDateRev0:(III)V", (year, 2, day))
            for day in (28, 29, 30)
        )
    for (method, args), expected in zip(cases, oracle, strict=True):
        result = execute_scalar(bc, jvm.AbsMethodID.decode(method), args, 200)
        assert (
            "void" if result.outcome is None else str(result.outcome).lower()
        ) == expected
        assert result.arguments == args
        if method.endswith("(Z)V"):
            assert type(result.calls[0].arguments[0]) is bool


def test_analysis_cli_uses_logical_seed_for_revision_entries(monkeypatch, capsys):
    import campaign
    import dynamic

    calls = []
    run = campaign.run_campaign

    def record(view, key, cfg):
        calls.append((key, view.physical[key]))
        return run(view, key, cfg)

    monkeypatch.setattr(campaign, "run_campaign", record)
    monkeypatch.chdir(ROOT)
    physical = SIZE.replace("pageSize:", "pageSizeRev0:")
    monkeypatch.setattr(sys, "argv", ["dynamic-analysis", physical])
    dynamic.analyse()
    assert calls == [(SIZE, physical)]


@pytest.mark.parametrize(
    "key, error",
    [
        ("jpamb.cases.Calls.divideViaHelper:(I)I", "divide by zero"),
        ("jpamb.cases.Incremental.lcmOf:([I)I", "divide by zero"),
        ("jpamb.cases.Incremental.mostCommon:([II)I", "out of bounds"),
    ],
)
def test_default_campaign_discovers_error_within_original_budget(key, error):
    from campaign import Config, run_campaign
    from campaign_snapshot import Snapshot

    view = Snapshot.load(ROOT / "target/decompiled", 0)
    record = run_campaign(view, key, Config())
    assert len(record.trials) == 24
    assert error in record.witnesses
    assert record.trials[record.witnesses[error]].execution.steps <= 200
