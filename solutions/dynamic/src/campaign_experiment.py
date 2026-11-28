"""Reproduce the independent three-mode dynamic comparison on complete snapshots."""

import argparse
import json
import os
import subprocess
from contextlib import redirect_stderr
from dataclasses import asdict
from functools import cache
from pathlib import Path
from tempfile import TemporaryDirectory
from time import perf_counter_ns

from campaign import Config, run_campaign
from campaign_io import DirectoryCampaignStore, decode_records, encode_records
from campaign_snapshot import Snapshot, affected_methods
from hybrid import update

import jpamb
import jvm
from jpamb.revision import diff_methods

ROOT = Path(__file__).resolve().parents[3]
ERRORS = (*tuple(q for q in jpamb.QUERIES if q != "ok"), "negative array size")


def classify(summaries, records):
    outcomes, conflicts = {}, []
    for key, summary in sorted(summaries.items()):
        witnesses = records[key].witnesses if key in records else {}
        static_errors = (
            set(summary["outcomes"]) - {"ok"} if summary is not None else set()
        )
        row = {}
        for error in sorted(set(ERRORS) | witnesses.keys() | static_errors):
            if error in witnesses:
                row[error] = "confirmed"
                if summary is not None and error not in summary["outcomes"]:
                    conflicts.append(
                        {"entry": key, "error": error, "trial": witnesses[error]}
                    )
            elif summary is None:
                row[error] = "unknown"
            elif error in summary["outcomes"]:
                row[error] = "unconfirmed"
            else:
                row[error] = "impossible"
        outcomes[key] = row
    return outcomes, conflicts


def static_reference(view, entries):
    """Fresh summaries from the team's context-sensitive interpreter."""
    return analyse_entries(view, entries, "potential")[0]


def analyse_entries(view, selected, policy):
    summaries, eligible, _, _ = _static_update(view, selected, policy)
    return summaries, eligible


def _static_update(view, selected, policy, *, previous=None, saved=None, mode="full"):
    entries = selected & view.methods.keys()
    if policy == "all":
        return dict.fromkeys(sorted(entries)), entries, {}, []

    from static import summarize_entry

    affected = set()
    if mode == "graph":
        changes = diff_methods(previous.methods, view.methods)
        affected = affected_methods(
            set().union(*changes.values()), previous.graph, view.graph
        )

    @cache
    def unchanged(method):
        physical = method.encode()
        if (
            physical not in view.logical
            or previous.logical[physical] != view.logical[physical]
        ):
            return False
        try:
            # The interpreter reads instructions and frame sizes. Comparing
            # decoded methods also covers frame changes omitted by the graph diff.
            return previous.bytecode.getmethod(method) == view.bytecode.getmethod(
                method
            )
        except NotImplementedError:
            return False

    summaries, records, reused = {}, {}, []
    with open(os.devnull, "w") as sink, redirect_stderr(sink):
        for key in sorted(entries):
            record = None
            if key not in view.unsupported:
                old = saved.get(key) if saved is not None else None
                if (
                    old is not None
                    and key not in affected
                    and all(unchanged(m) for m in old.dependencies)
                ):
                    record = old
                    reused.append(key)
                else:
                    record = summarize_entry(
                        view.bytecode,
                        jvm.AbsMethodID.decode(view.physical[key]),
                        nullable_arrays=True,
                    )
            records[key] = record
            summaries[key] = record.value if record is not None else None
    eligible = {
        key
        for key, summary in summaries.items()
        if summary is None or bool(set(summary["outcomes"]) - {"ok"})
    }
    return summaries, eligible, records, reused


def _counts(result):
    decisions = result.decisions.values()
    return {
        "campaigns_rerun": sum(d.action == "rerun" for d in decisions),
        "campaigns_reused": sum(d.action == "reuse" for d in decisions),
        "fallbacks": sum(d.fallback for d in decisions),
        "call_replays": sum(len(d.replays) for d in decisions),
        "leaf_executions": sum(
            r.nested_calls == 0 for d in decisions for r in d.replays
        ),
        "unsupported_entries": sum(d.action == "unsupported" for d in decisions),
        "incomplete_campaigns": sum(
            not record.complete for record in result.records.values()
        ),
        "unsupported_trials": sum(
            t.execution.outcome == "unsupported"
            for record in result.records.values()
            for t in record.trials
        ),
        "cutoffs": sum(
            t.execution.outcome == "step limit reached"
            for record in result.records.values()
            for t in record.trials
        ),
    }


def compare(
    before,
    after,
    before_rev,
    after_rev,
    selected,
    config,
    policy,
    edit,
    traces,
    scratch,
    removed=(),
    *,
    store=None,
    team_store=None,
):
    old = Snapshot.load(before, before_rev)
    old_static, eligible, old_summaries, _ = _static_update(old, selected, policy)
    old_eligible = eligible
    if team_store is not None:
        from team_checkpoint import TeamCheckpoint

        if store is not None:
            raise ValueError("Choose one campaign store")
        team_old = TeamCheckpoint(team_store, old, selected, config, policy)
        stored = team_old.load(old_eligible)
    else:
        stored = (
            store.load(old.identity, old_eligible, config) if store is not None else {}
        )
    # The normal no-edit scheduler validates revision, engine, config and trials,
    # and fills each missing or incompatible entry with a fresh campaign.
    prepared = update(old, old, stored, old_eligible, config, "graph")
    initial = prepared.records
    cache = scratch / "before.json"
    cache.write_text(encode_records(initial))
    modes = {}
    baseline = None
    reference_static = {}
    reference_outcomes = {}
    new_identity = None
    for mode in ("full", "graph", "behaviour"):
        start = perf_counter_ns()
        prior = None if mode == "full" else Snapshot.load(before, before_rev)
        new = Snapshot.load(after, after_rev)
        if prior is not None and prior.identity != old.identity:
            raise ValueError("Old snapshot changed during comparison")
        if new_identity is None:
            new_identity = new.identity
        elif new.identity != new_identity:
            raise ValueError("New snapshot changed during comparison")
        unknown = selected - new.methods.keys() - old.methods.keys()
        if unknown:
            raise ValueError(f"Unknown selected method IDs: {sorted(unknown)}")
        saved = {} if mode == "full" else decode_records(cache.read_text())
        new_static, eligible, _, static_reused = _static_update(
            new,
            selected,
            policy,
            previous=prior,
            saved=None if mode == "full" else old_summaries,
            mode=mode,
        )
        result = update(prior, new, saved, eligible, config, mode, removed=removed)
        outcomes, conflicts = classify(new_static, result.records)
        (scratch / f"{mode}.json").write_text(encode_records(result.records))
        elapsed = perf_counter_ns() - start
        if mode == "full":
            baseline, reference_static, reference_outcomes = (
                result,
                new_static,
                outcomes,
            )
        keys = set(selected) & new.methods.keys()
        wrong = sorted(
            key
            for key in keys
            if result.records.get(key) != baseline.records.get(key)
            or outcomes[key] != reference_outcomes[key]
            or new_static[key] != reference_static[key]
        )
        modes[mode] = {
            "mismatches": wrong,
            "elapsed_ns": elapsed,
            "counts": _counts(result),
            "static_entries_requested": len(new_static) - len(static_reused)
            if policy == "potential"
            else 0,
            "static_reused": static_reused,
            "decisions": {k: asdict(v) for k, v in result.decisions.items()},
            "evicted": result.evicted,
        }
    git = subprocess.run(
        ["git", "rev-parse", "HEAD"],
        cwd=ROOT,
        check=False,
        capture_output=True,
        text=True,
    )
    report = {
        "edit": edit,
        "implementation_sha": git.stdout.strip() or None,
        "config": asdict(config),
        "policy": policy,
        "array_input_domain": "nullable int[]",
        "old_revision": old.identity,
        "old_campaigns_loaded": sorted(
            k
            for k, decision in prepared.decisions.items()
            if decision.action == "reuse"
        ),
        "new_revision": new.identity,
        "graph_to_behaviour_time_ratio": modes["graph"]["elapsed_ns"]
        / modes["behaviour"]["elapsed_ns"],
        "benchmark_methods": len(new.methods),
        "selected": sorted(selected),
        "changes": result.changes,
        "affected": result.affected,
        "old_graph": old.graph,
        "new_graph": new.graph,
        "static": {"old": old_static, "new": reference_static},
        "outcomes": outcomes,
        "discrepancies": conflicts,
        "modes": modes,
        "first_witnesses": {k: v.witnesses for k, v in result.records.items()},
    }
    if traces:
        report["old_campaigns"] = json.loads(cache.read_text())
        report["campaigns"] = json.loads((scratch / "behaviour.json").read_text())
    agreed = not conflicts and not any(row["mismatches"] for row in modes.values())
    if team_store is not None and agreed:
        team_new = TeamCheckpoint(team_store, new, selected, config, policy)
        team_old.save(old_static, initial, classify(old_static, initial)[0])
        team_new.save(reference_static, result.records, outcomes)
        report["team_checkpoint"] = str(team_new.store.root)
    if store is not None and agreed:
        store.save(old.identity, old_eligible, config, initial)
        store.save(new.identity, eligible, config, result.records)
    return report


def pagination_folders(scratch, edit="default"):
    # Two complete decoded copies of the team's class, with identical physical names.
    file = "Incremental.json"
    suite, eff = jpamb.setup()
    if not suite.decompiled_folder.is_dir():
        suite = jpamb.Suite(ROOT)
    raw = suite.findclass(jvm.ClassName("jpamb.cases.Incremental"), eff=eff)
    before, after = scratch / "old", scratch / "new"
    before.mkdir()
    after.mkdir()
    (before / file).write_text(json.dumps(raw))
    method = next(m for m in raw["methods"] if m["name"] == "pageSizeRev0")
    ops = method["code"]["bytecode"]
    if edit == "default":
        literal = ops[2]["value"]
        if literal != {"type": "integer", "value": 10}:
            raise ValueError("Pagination fixture requires the original default of 10")
        literal["value"] = 11
    else:
        if ops[5]["value"]["value"] != 50 or ops[6]["condition"] != "le":
            raise ValueError("Expected the original requested <= 50 branch")
        ops[5]["value"]["value"] = 51
        ops[6]["condition"] = "lt"
    (after / file).write_text(json.dumps(raw))
    return before, after


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    fresh = commands.add_parser(
        "fresh",
        help="write full campaign records in the supplied method processing order",
    )
    fresh.add_argument("folder", type=Path)
    fresh.add_argument("entries", nargs="+")
    fresh.add_argument("--revision", type=int)
    demo = commands.add_parser(
        "pagination", help="change the default page size from 10 to 11"
    )
    demo.add_argument(
        "--all-team-entries",
        action="store_true",
        help="select all 20 team Rev0 methods",
    )
    demo.add_argument("--edit", choices=["default", "boundary"], default="default")
    files = commands.add_parser("compare", help="compare complete JVM2JSON folders")
    files.add_argument("before", type=Path)
    files.add_argument("after", type=Path)
    files.add_argument("--before-revision", type=int)
    files.add_argument("--after-revision", type=int)
    files.add_argument(
        "--entry", action="append", required=True, help="full logical method ID"
    )
    files.add_argument("--edit", default="custom")
    files.add_argument(
        "--removed",
        action="append",
        default=[],
        help="intentional logical removal across suffixes; repeat for each ID",
    )
    for cmd in (demo, files):
        storage = cmd.add_mutually_exclusive_group()
        storage.add_argument(
            "--team-store",
            type=Path,
            help="persist summaries and lossless campaign traces in the team per-method Store",
        )
        storage.add_argument(
            "--campaign-store",
            type=Path,
            help="load the previous revision's campaigns and save validated checkpoints here",
        )
        cmd.add_argument(
            "--policy",
            choices=["all", "potential"],
            default="all",
            help="all selected entries or only possible/unknown static errors",
        )
        cmd.add_argument(
            "--traces", action="store_true", help="include all new trial records"
        )
    for cmd in (demo, files, fresh):
        cmd.add_argument("--seed", type=int, default=Config.seed)
        cmd.add_argument("--attempts", type=int, default=Config.attempts)
        cmd.add_argument("--limit", type=int, default=Config.limit)
    args = parser.parse_args()
    config = Config(args.seed, args.attempts, args.limit)
    if args.command == "fresh":
        view = Snapshot.load(args.folder, args.revision)
        print(
            encode_records(
                {key: run_campaign(view, key, config) for key in args.entries}
            )
        )
        return 0
    with TemporaryDirectory() as tmp:
        scratch = Path(tmp)
        if args.command == "pagination":
            before, after = pagination_folders(scratch, args.edit)
            old_rev = new_rev = 0
            entries = {
                "jpamb.cases.Incremental." + method
                for method in (
                    "pageSize:(I)I",
                    "pageCount:(II)I",
                    "itemsOnPage:(III)I",
                    "lastPageItems:(II)I",
                    "gcd:(II)I",
                )
            }
            if args.all_team_entries:
                team = Snapshot.load(before, old_rev)
                entries = {
                    key
                    for key, physical in team.physical.items()
                    if "Rev0:" in physical
                }
            edit = (
                "pagination-default-10-to-11"
                if args.edit == "default"
                else "pagination-equivalent-upper-bound"
            )
        else:
            before, after = args.before, args.after
            old_rev, new_rev = args.before_revision, args.after_revision
            entries, edit = set(args.entry), args.edit
        report = compare(
            before,
            after,
            old_rev,
            new_rev,
            entries,
            config,
            args.policy,
            edit,
            args.traces,
            scratch,
            getattr(args, "removed", ()),
            team_store=args.team_store,
            store=DirectoryCampaignStore(args.campaign_store)
            if args.campaign_store
            else None,
        )
    print(json.dumps(report, indent=2, sort_keys=True))
    return int(
        any(row["mismatches"] for row in report["modes"].values())
        or bool(report["discrepancies"])
    )


if __name__ == "__main__":
    raise SystemExit(main())
