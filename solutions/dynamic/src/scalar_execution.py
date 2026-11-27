"""Observations from bounded execution of the course's static integer methods."""

from collections.abc import Mapping
from dataclasses import dataclass, replace

from recorded_calls import LeafReturn, RecordedCall, ScalarTrial

import jpamb
import jvm


class ScalarBytecode(jpamb.Bytecode):
    """Bytecode for one snapshot. Verify the replay model on method entry."""

    def __init__(self, suite: jpamb.Suite, eff: jpamb.Effect, *, revision: str):
        super().__init__(suite, eff)
        self.revision = revision

    def getmethod(self, methodid: jvm.AbsMethodID) -> jvm.Method:
        if methodid not in self.methods:
            signature = methodid.extension
            if signature.return_type not in (None, jvm.Int(), jvm.Boolean()) or any(
                p not in (jvm.Int(), jvm.Boolean()) for p in signature.params
            ):
                raise NotImplementedError(f"Expected a scalar method: {methodid}")
            try:
                methods = self.suite.findclass(methodid.classname, eff=self.eff)[
                    "methods"
                ]
            except FileNotFoundError as exc:
                raise NotImplementedError(f"Missing class for {methodid}") from exc
            for raw in methods:
                if raw["name"] != signature.name:
                    continue
                if (
                    jvm.Parameters.from_json(raw["params"], annotated=True)
                    != signature.params
                ):
                    continue
                returns = raw["returns"]["type"]
                if (
                    jvm.Type.from_json(returns) if returns is not None else None
                ) != signature.return_type:
                    continue
                code = raw["code"]
                if "static" not in raw["access"] or not code or code["exceptions"]:
                    raise NotImplementedError(
                        f"Expected static code without exception handlers: {methodid}"
                    )
                self.methods[methodid] = jvm.Method.from_json(methodid, raw)
                break
            else:
                raise NotImplementedError(f"Missing implementation for {methodid}")
        return self.methods[methodid]


@dataclass(frozen=True)
class Invocation:
    parent: int | None  # index of the enclosing invocation, None for the entry frame
    site: int  # instruction index in the invoking frame
    method: str  # physical method and descriptor, resolved inside this snapshot
    arguments: tuple[int, ...]
    start: int  # completed instruction count immediately after invokestatic
    end: int | None = None  # includes the callee's return or throw
    outcome: int | str | None = None


@dataclass(frozen=True)
class ScalarExecution:
    revision: str
    entry: str
    arguments: tuple[int, ...]
    limit: int
    steps: int
    outcome: int | bool | str | None
    entry_path: tuple[int, ...]
    calls: tuple[Invocation, ...]
    diagnostic: str | None = None

    def leaf_return(self) -> LeafReturn | None:
        if (
            type(self.outcome) is int
            and not self.calls
            and all(type(a) is int for a in self.arguments)
        ):
            return LeafReturn(self.outcome, self.steps)
        return None

    def replay_trial(self, logical_ids: Mapping[str, str]) -> ScalarTrial | None:
        """Export only evidence covered by the direct scalar leaf replay check."""
        if self.entry not in logical_ids or any(
            type(a) is not int for a in self.arguments
        ):
            return None
        complete = type(self.outcome) is int or self.outcome == "divide by zero"
        records = []
        for call in self.calls:
            if (
                call.parent is not None
                or any(type(a) is not int for a in call.arguments)
                or type(call.outcome) is not int
                or call.end is None
                or call.method not in logical_ids
            ):
                complete = False
                break
            records.append(
                RecordedCall(
                    call.site,
                    logical_ids[call.method],
                    call.arguments,
                    LeafReturn(call.outcome, call.end - call.start),
                )
            )
        return ScalarTrial(
            self.revision,
            logical_ids[self.entry],
            self.arguments,
            self.outcome if complete else None,
            self.entry_path,
            tuple(records) if complete else None,
        )


class CallTrace:
    """A per-trial stack of indices into an append-only invocation sequence."""

    def __init__(self):
        self.steps = 0
        self.entry_path: list[int] = []
        self.calls: list[Invocation] = []
        self.active: list[int] = []
        self.root_value: int | None = None

    def enter(self, site, method, arguments):
        parent = self.active[-1] if self.active else None
        self.active.append(len(self.calls))
        self.calls.append(
            Invocation(parent, site, method.encode(), arguments, self.steps)
        )

    def finish_call(self, value):
        index = self.active.pop()
        self.calls[index] = replace(self.calls[index], outcome=value, end=self.steps)
