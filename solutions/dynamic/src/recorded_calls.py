"""Trial-level replay for a single edit to a pure integer leaf.

Every executed call in a comparable trial goes directly from the entry to a
pure integer leaf. A runner encountering deeper calls or heap effects must
mark the trace incomplete. Only entry-frame coverage guides input selection.
The driver checks caller identity, unchanged campaign policy and eligibility.
A reuse decision here covers only the supplied trial.
"""

from collections.abc import Callable
from dataclasses import dataclass
from typing import Literal


def _is_jvm_int(value: object) -> bool:
    return type(value) is int and -(2**31) <= value < 2**31


def int_arguments(values: tuple[int, ...]) -> tuple[int, ...]:
    snapshot = tuple(values)
    if not all(_is_jvm_int(v) for v in snapshot):
        raise ValueError("scalar replay requires JVM int arguments")
    return snapshot


@dataclass(frozen=True)
class LeafReturn:
    """A normal return from a pure integer leaf and its consumed instructions."""

    value: int
    steps: int

    def __post_init__(self):
        if not _is_jvm_int(self.value):
            raise ValueError("expected a JVM int return")
        if type(self.steps) is not int or self.steps < 1:
            raise ValueError("a completed leaf must consume at least one instruction")


@dataclass(frozen=True)
class RecordedCall:
    site: int  # instruction index in the entry method
    callee: str  # logical method ID, including descriptor
    arguments: tuple[int, ...]
    returned: LeafReturn

    def __post_init__(self):
        object.__setattr__(self, "arguments", int_arguments(self.arguments))


@dataclass(frozen=True)
class ScalarTrial:
    revision: str
    entry: str
    arguments: tuple[int, ...]
    outcome: int | Literal["divide by zero", "step limit reached"] | None
    entry_path: tuple[int, ...]
    calls: tuple[RecordedCall, ...] | None  # None for a missing or incomplete trace

    def __post_init__(self):
        object.__setattr__(self, "arguments", int_arguments(self.arguments))
        object.__setattr__(self, "entry_path", tuple(self.entry_path))
        if self.calls is not None:
            object.__setattr__(self, "calls", tuple(self.calls))


@dataclass(frozen=True)
class ReplayDecision:
    action: Literal["reuse", "rerun"]
    reason: str
    call_index: int | None = None


def check_leaf_edit(
    trial: ScalarTrial | None,
    new_revision: str,
    edited_leaf: str,
    run_leaf: Callable[[str, str, tuple[int, ...]], LeafReturn | None],
) -> ReplayDecision:
    """Replay the edited leaf on each actual argument tuple in execution order.

    run_leaf resolves the logical ID in the requested revision. It returns
    None for an exception, cutoff, heap effect, nested call or unsupported
    execution. Equal step costs preserve the caller's remaining global fuel.
    """
    if trial is None or trial.calls is None:
        return ReplayDecision("rerun", "Missing or incomplete call trace")
    if not _is_jvm_int(trial.outcome) and trial.outcome != "divide by zero":
        return ReplayDecision("rerun", "No comparable caller outcome")
    if trial.entry == edited_leaf:
        return ReplayDecision("rerun", "Entry method changed")

    compared = 0
    for index, call in enumerate(trial.calls):
        if call.callee != edited_leaf:
            continue
        old = run_leaf(trial.revision, edited_leaf, call.arguments)
        if old is None or old != call.returned:
            return ReplayDecision(
                "rerun", "Old replay could not verify the record", index
            )
        new = run_leaf(new_revision, edited_leaf, call.arguments)
        if new is None:
            return ReplayDecision("rerun", "New leaf execution is incomparable", index)
        if old.value != new.value:
            return ReplayDecision(
                "rerun", f"Return changed from {old.value} to {new.value}", index
            )
        if old.steps != new.steps:
            return ReplayDecision(
                "rerun", f"Leaf cost changed from {old.steps} to {new.steps}", index
            )
        compared += 1

    if compared == 0:
        return ReplayDecision("reuse", "Complete trace did not reach the edited leaf")
    return ReplayDecision("reuse", "All reached calls to the edited leaf agree")
