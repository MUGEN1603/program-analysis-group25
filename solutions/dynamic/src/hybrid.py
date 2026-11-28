"""Incremental dynamic scheduling. The caller supplies the new eligible logical IDs."""

from dataclasses import dataclass, replace

from campaign import (
    SCHEMA,
    Campaign,
    Config,
    engine_identity,
    run_campaign,
    supports_signature,
)
from campaign_snapshot import Snapshot, affected_methods
from dynamic import execute_scalar
from recorded_calls import check_leaf_edit

import jvm
from jpamb.revision import diff_methods


@dataclass(frozen=True)
class Replay:
    trial: int
    revision: str
    method: str
    arguments: tuple[int, ...]
    outcome: int | str | None
    steps: int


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
    trials = []
    for trial in record.trials:
        execution = trial.execution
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


def _check_campaign(record, old, new, leaf, affected):
    replays = []
    for trial in record.trials:
        execution = trial.execution
        if type(execution.outcome) is not int:
            return Decision(
                "rerun",
                "Caller outcome outside pure integer replay",
                trial.ordinal,
                replays=tuple(replays),
                fallback=True,
            )
        if any(
            call.parent is None and old.logical.get(call.method) in affected - {leaf}
            for call in execution.calls
        ):
            return Decision(
                "rerun",
                "Affected indirect call requires a fresh trace",
                trial.ordinal,
                replays=tuple(replays),
                fallback=True,
            )

        def replay(revision, key, args, ordinal=trial.ordinal):
            view = old if revision == old.identity else new
            physical = jvm.AbsMethodID.decode(view.physical[key])
            result = execute_scalar(view.bytecode, physical, args, record.config.limit)
            replays.append(
                Replay(ordinal, revision, key, args, result.outcome, result.steps)
            )
            return result.leaf_return()

        decision = check_leaf_edit(
            execution.replay_trial(old.logical), new.identity, leaf, replay
        )
        if decision.action == "rerun":
            return Decision(
                "rerun",
                decision.reason,
                trial.ordinal,
                decision.call_index,
                tuple(replays),
                fallback=not decision.reason.startswith(
                    ("Return changed", "Leaf cost changed")
                ),
            )
    return Decision(
        "reuse",
        "All affected trial observations agree"
        if replays
        else "All trials completed without calling the changed method",
        replays=tuple(replays),
    )


def _decide(key, mode, record, old, new, config, changes, changed, affected):
    if mode == "full":
        return Decision("rerun", "Fresh reference")
    if key in changed:
        return Decision("rerun", "Entry changed")
    if not _compatible(record, old, key, config):
        return Decision("rerun", "Missing or incompatible campaign")
    if key in old.unsupported:
        return Decision("rerun", "Previously unsupported dependencies", fallback=True)
    if key not in affected:
        if old.physical != new.physical and any(
            t.execution.outcome == "unsupported" for t in record.trials
        ):
            return Decision(
                "rerun", "Refresh unsupported execution diagnostics", fallback=True
            )
        return Decision("reuse", "Outside old and new caller closure")
    if mode == "graph":
        return Decision("rerun", "In old or new caller closure")
    if key in old.heap_methods or key in new.heap_methods:
        return Decision(
            "rerun",
            "Affected array campaign requires a fresh heap trace",
            fallback=True,
        )
    if len(changed) != 1 or not changes["modified"]:
        return Decision("rerun", "Replay requires one modified method", fallback=True)
    (leaf,) = changes["modified"]
    sig = jvm.AbsMethodID.decode(new.physical[leaf]).extension
    if (
        new.graph[leaf]
        or old.graph[leaf]
        or sig.return_type != jvm.Int()
        or any(p != jvm.Int() for p in sig.params)
    ):
        return Decision("rerun", "Edit outside pure integer leaf replay", fallback=True)
    return _check_campaign(record, old, new, leaf, affected)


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
    for key in sorted(set(eligible) & new.methods.keys()):
        reason = new.unsupported.get(key)
        if reason or not supports_signature(jvm.AbsMethodID.decode(new.physical[key])):
            decisions[key] = Decision(
                "unsupported", reason or "unsupported entry signature", fallback=True
            )
            continue
        record = saved.get(key)
        decision = _decide(
            key, mode, record, old, new, config, changes, changed, affected
        )
        if decision.action == "rerun":
            record = runner(new, key, config)
        else:
            record = _carry(record, old, new)
        records[key] = record
        decisions[key] = replace(decision, complete=record.complete)
    return Update(
        changes,
        sorted(affected),
        records,
        decisions,
        sorted(saved.keys() - records.keys()),
    )
