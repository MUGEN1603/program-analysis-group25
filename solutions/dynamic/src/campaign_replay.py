"""Check affected direct calls and rebuild their nested evidence in caller coordinates."""

from dataclasses import dataclass, replace
from itertools import pairwise

from array_values import IntArray
from campaign import INCONCLUSIVE
from dynamic import execute_scalar

import jvm


@dataclass(frozen=True)
class Replay:
    trial: int
    revision: str
    method: str
    arguments: tuple[int | bool | IntArray, ...]
    outcome: int | bool | str | IntArray | None
    steps: int
    arguments_after: tuple | None
    nested_calls: int


class ReplayMismatch(Exception):
    def __init__(self, reason, index=None, *, fallback=False):
        super().__init__(reason)
        self.index = index
        self.fallback = fallback


def _nested(result, root, start):
    """Standalone callee steps and parent indices start at zero."""
    return tuple(
        replace(
            call,
            parent=root if call.parent is None else root + 1 + call.parent,
            start=start + call.start,
            end=start + call.end,
        )
        for call in result.calls
    )


def _difference(call, result, arguments_after):
    if type(result.outcome) is not type(call.outcome) or result.outcome != call.outcome:
        return f"Return or exception changed from {call.outcome} to {result.outcome}"
    if result.steps != call.end - call.start:
        return "Call instruction cost changed"
    if arguments_after != getattr(call, "arguments_after", None):
        return "Caller-visible array contents changed"
    if result.heap_after != call.heap_after:
        return "Call allocation changed"
    return None


def _check_call(ex, index, stop, dest, old, new, key, ordinal, log):
    call = ex.calls[index]
    before = call.heap_before
    if (
        call.end is None
        or call.heap_after is None
        or not 0 < call.start < call.end <= ex.steps <= ex.limit
        or not 0 <= before.objects <= len(ex.arguments) + call.start
    ):
        raise ReplayMismatch("Incomplete call or heap trace", index, fallback=True)

    for view in (old, new):
        method = jvm.AbsMethodID.decode(view.physical[key])
        try:
            result = execute_scalar(
                view.bytecode,
                method,
                call.arguments,
                ex.limit - call.start,
                heap_before=before,
            )
        except ValueError as exc:
            raise ReplayMismatch(
                "Invalid recorded call arguments", index, fallback=True
            ) from exc
        after = getattr(result, "arguments_after", None)
        log.append(
            Replay(
                ordinal,
                view.identity,
                key,
                call.arguments,
                result.outcome,
                result.steps,
                after,
                len(result.calls),
            )
        )
        if result.outcome in INCONCLUSIVE:
            raise ReplayMismatch("Inconclusive call replay", index, fallback=True)
        difference = _difference(call, result, after)
        if difference:
            if view is old:
                raise ReplayMismatch(
                    f"Old replay differs from saved observation: {difference}",
                    index,
                    fallback=True,
                )
            raise ReplayMismatch(difference, index)
        if (
            view is old
            and _nested(result, index, call.start) != ex.calls[index + 1 : stop]
        ):
            raise ReplayMismatch(
                "Old nested replay differs from saved trace", index, fallback=True
            )

    return (replace(call, method=new.physical[key]), *_nested(result, dest, call.start))


def refresh_trial(ex, entry, old, new, affected, ordinal, log):
    if ex.outcome in INCONCLUSIVE:
        raise ReplayMismatch("Incomplete caller execution", fallback=True)

    roots = [i for i, call in enumerate(ex.calls) if call.parent is None]
    ops = old.methods[entry]["code"]["bytecode"]
    sites = []
    for site in ex.entry_path:
        if not 0 <= site < len(ops):
            raise ReplayMismatch("Invalid entry coverage trace", fallback=True)
        op = ops[site]
        if op["opr"] == "invoke" and op["access"] == "static":
            sites.append((site, jvm.AbsMethodID.from_json(op["method"]).encode()))
    if sites != [
        (ex.calls[i].site, old.logical.get(ex.calls[i].method)) for i in roots
    ] or (ex.calls and (not roots or roots[0] != 0)):
        raise ReplayMismatch("Incomplete direct call trace", fallback=True)

    calls = []
    for index, stop in pairwise([*roots, len(ex.calls)]):
        call = ex.calls[index]
        key = old.logical[call.method]
        if key in affected:
            calls.extend(
                _check_call(ex, index, stop, len(calls), old, new, key, ordinal, log)
            )
        else:
            # Earlier replays may have changed the number of nested occurrences.
            shift = len(calls) - index
            for saved in ex.calls[index:stop]:
                calls.append(
                    replace(
                        saved,
                        method=new.physical[old.logical[saved.method]],
                        parent=None if saved.parent is None else saved.parent + shift,
                    )
                )
    return replace(
        ex, revision=new.identity, entry=new.physical[entry], calls=tuple(calls)
    )
