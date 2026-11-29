"""Incremental dynamic scheduling. The caller supplies the new eligible logical IDs."""

from dataclasses import dataclass, field, replace
from time import perf_counter_ns

from campaign import (
    SCHEMA,
    Campaign,
    Config,
    engine_identity,
    run_campaign,
    supports_signature,
)
from campaign_replay import Replay, ReplayMismatch, refresh_trial
from campaign_snapshot import Snapshot, affected_methods

import jvm
from jpamb.revision import diff_methods


@dataclass(frozen=True)
class Decision:
    action: str
    reason: str
    trial: int | None = None
    call: int | None = None
    replays: tuple[Replay, ...] = ()
    complete: bool = False
    fallback: bool = False


@dataclass
class Update:
    changes: dict[str, list[str]]
    affected: list[str]
    records: dict[str, Campaign]
    decisions: dict[str, Decision]
    evicted: list[str]
    replay_ns: int = field(default=0, compare=False)
    fuzz_ns: int = field(default=0, compare=False)


def _compatible(record, old, key, config):
    if record is None or record.schema != SCHEMA or record.engine != engine_identity():
        return False
    if (
        record.revision != old.identity
        or record.entry != key
        or record.config != config
    ):
        return False
    return len(record.trials) == config.attempts and all(
        trial.ordinal == i
        and trial.execution.revision == old.identity
        and trial.execution.entry == old.physical.get(key)
        and trial.execution.limit == config.limit
        for i, trial in enumerate(record.trials)
    )


def _carry(record, old, new):
    """Rebind physical IDs on every occurrence, including repeated nested calls."""
    if old.identity == new.identity:
        return record
    renamed = []
    for physical, logical in old.logical.items():
        if logical in new.physical:
            renamed.append((physical, new.physical[logical]))
    renamed.sort(key=lambda pair: len(pair[0]), reverse=True)
    trials = []
    for trial in record.trials:
        execution = trial.execution
        diagnostic = execution.diagnostic
        if diagnostic is not None:
            for before, after in renamed:
                diagnostic = diagnostic.replace(before, after)
            execution = replace(execution, diagnostic=diagnostic)
        calls = tuple(
            replace(call, method=new.physical[old.logical[call.method]])
            for call in execution.calls
        )
        execution = replace(
            execution,
            revision=new.identity,
            entry=new.physical[record.entry],
            calls=calls,
        )
        trials.append(replace(trial, execution=execution))
    return replace(record, revision=new.identity, trials=tuple(trials))


def _check_campaign(record, old, new, affected):
    replays = []
    trials = []
    for trial in record.trials:
        try:
            execution = refresh_trial(
                trial.execution,
                record.entry,
                old,
                new,
                affected,
                trial.ordinal,
                replays,
            )
        except ReplayMismatch as exc:
            return Decision(
                "rerun",
                str(exc),
                trial.ordinal,
                exc.index,
                tuple(replays),
                fallback=exc.fallback,
            ), None
        trials.append(replace(trial, execution=execution))
    reason = (
        "All affected trial observations agree"
        if replays
        else "All trials completed without calling an affected method"
    )
    return (
        Decision("reuse", reason, replays=tuple(replays)),
        replace(record, revision=new.identity, trials=tuple(trials)),
    )


def _decide(key, mode, record, old, new, config, changed, affected):
    if mode == "full":
        return Decision("rerun", "Fresh reference")
    if key in changed:
        return Decision("rerun", "Entry changed")
    if not _compatible(record, old, key, config):
        return Decision("rerun", "Missing or incompatible campaign")
    if key in old.unsupported:
        return Decision("rerun", "Previously unsupported dependencies", fallback=True)
    if key not in affected:
        return Decision("reuse", "Outside old and new caller closure")
    if mode == "graph":
        return Decision("rerun", "In old or new caller closure")
    # An affected unchanged caller needs trial-level replay before scheduling.
    return None


def update(
    old: Snapshot | None,
    new: Snapshot,
    saved: dict[str, Campaign],
    eligible,
    config: Config,
    mode: str,
    *,
    runner=run_campaign,
    removed=(),
) -> Update:
    if mode not in {"full", "graph", "behaviour"} or (mode != "full" and old is None):
        raise ValueError(
            "Expected full mode or an old snapshot for an incremental mode"
        )
    changes = diff_methods(old.methods if old is not None else {}, new.methods)
    if (
        old is not None
        and old.revision_number != new.revision_number
        and changes["removed"]
        and set(changes["removed"]) != set(removed)
    ):
        raise ValueError(
            f"Unverified removals across revision suffixes; materialize carry-forward or declare intentional removals: {changes['removed']}"
        )
    changed = set().union(*changes.values())
    affected = affected_methods(changed, old.graph if old else {}, new.graph)
    records = {}
    decisions = {}
    replay_ns = fuzz_ns = 0
    for key in sorted(set(eligible) & new.methods.keys()):
        reason = new.unsupported.get(key)
        if reason or not supports_signature(jvm.AbsMethodID.decode(new.physical[key])):
            decisions[key] = Decision(
                "unsupported", reason or "unsupported entry signature", fallback=True
            )
            continue
        record = saved.get(key)
        decision = _decide(key, mode, record, old, new, config, changed, affected)
        if decision is None:
            start = perf_counter_ns()
            decision, record = _check_campaign(record, old, new, affected)
            replay_ns += perf_counter_ns() - start
        elif decision.action == "reuse":
            record = _carry(record, old, new)
        if decision.action == "rerun":
            start = perf_counter_ns()
            record = runner(new, key, config)
            fuzz_ns += perf_counter_ns() - start
        records[key] = record
        decisions[key] = replace(decision, complete=record.complete)
    return Update(
        changes,
        sorted(affected),
        records,
        decisions,
        sorted(saved.keys() - records.keys()),
        replay_ns,
        fuzz_ns,
    )
