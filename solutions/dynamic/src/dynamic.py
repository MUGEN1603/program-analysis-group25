import operator
import random
import re
import sys

from array_values import (
    EMPTY_HEAP,
    MAX_ARRAY_CELLS,
    HeapPosition,
    IntArray,
    arguments_after,
    initialize_arguments,
    observe,
    supports_signature,
)
from scalar_execution import ArrayExecution, CallTrace, ScalarBytecode, ScalarExecution

import jpamb
import jvm
import jvm.state as jvmc


def int32(value: int) -> int:
    return (value + (1 << 31)) % (1 << 32) - (1 << 31)


def binary(op, v1: int, v2: int) -> int | str:
    match op:
        case jvm.BinaryOpr.Add:
            return int32(v1 + v2)
        case jvm.BinaryOpr.Sub:
            return int32(v1 - v2)
        case jvm.BinaryOpr.Mul:
            return int32(v1 * v2)
        case jvm.BinaryOpr.Div | jvm.BinaryOpr.Rem:
            if v2 == 0:
                return "divide by zero"
            quotient = abs(v1) // abs(v2)
            if (v1 < 0) != (v2 < 0):
                quotient = -quotient
            if op == jvm.BinaryOpr.Div:
                return int32(quotient)
            return v1 - quotient * v2
        case _:
            raise NotImplementedError(f"Unhandled binary {op!r}")


_COMPARISONS = {
    jvm.CmpOpr.Eq: operator.eq,
    jvm.CmpOpr.Ne: operator.ne,
    jvm.CmpOpr.Lt: operator.lt,
    jvm.CmpOpr.Le: operator.le,
    jvm.CmpOpr.Gt: operator.gt,
    jvm.CmpOpr.Ge: operator.ge,
}


def compare(op, v1: int, v2: int) -> bool:
    return _COMPARISONS[op](v1, v2)


def integer(value: jvmc.StackValue) -> int:
    if not isinstance(value, jvmc.StackInt):
        raise NotImplementedError(f"Expected an integer operand, received {value!r}")
    return value.value


def reference(value: jvmc.StackValue) -> int:
    if not isinstance(value, jvmc.StackReference):
        raise NotImplementedError(f"Expected a reference operand, received {value!r}")
    return value.value


_ASSERTION = jvm.ClassName("java.lang.AssertionError")
_ASSERTION_INIT = jvm.AbsMethodID.decode("java.lang.AssertionError.<init>:()V")


def is_assertion(heap: jvmc.Heap, value: jvmc.StackValue) -> bool:
    if not isinstance(value, jvmc.StackReference) or value.value == 0:
        return False
    obj = heap[value]
    return isinstance(obj, jvmc.HeapObject) and obj.classname == _ASSERTION


def step(
    bc: jpamb.Bytecode, state: jvmc.State, *, trace: CallTrace | None = None
) -> tuple[jvmc.PC, jvmc.State | str]:
    frame = state.frames.peek()
    pc = frame.pc
    opr = bc[pc]
    if trace is None:
        print(f"Stepping {pc}:\n > {opr}", file=sys.stderr)
    match opr:
        case jvm.Push(type=jvm.Int(), value=v):
            frame.stack.push(jvmc.StackInt(v))
        case jvm.Push(type=jvm.Reference(), value=0):
            frame.stack.push(jvmc.StackReference(0))
        case jvm.Load(type=jvm.Int() | jvm.Reference(), index=i):
            frame.stack.push(frame.locals[i])
        case jvm.Store(type=jvm.Int() | jvm.Reference(), index=i):
            frame.locals[i] = frame.stack.pop()
        case jvm.Incr(index=i, amount=n):
            frame.locals[i] = jvmc.StackInt(int32(integer(frame.locals[i]) + n))
        case jvm.Binary(type=jvm.Int(), operant=op):
            right = integer(frame.stack.pop())
            value = binary(op, integer(frame.stack.pop()), right)
            if isinstance(value, str):
                return pc, value
            frame.stack.push(jvmc.StackInt(value))
        case jvm.If(condition=op, target=target) | jvm.Ifz(condition=op, target=target):
            if op in (jvm.CmpOpr.Is, jvm.CmpOpr.IsNot):
                right = reference(frame.stack.pop()) if isinstance(opr, jvm.If) else 0
                left = reference(frame.stack.pop())
                matched = (left == right) if op == jvm.CmpOpr.Is else (left != right)
            else:
                right = integer(frame.stack.pop()) if isinstance(opr, jvm.If) else 0
                left = integer(frame.stack.pop())
                matched = compare(op, left, right)
            if matched:
                frame.pc = pc % target
                return pc, state
        case jvm.Goto(target=target):
            frame.pc = pc % target
            return pc, state
        case jvm.InvokeStatic(method=method):
            if not supports_signature(method):
                raise NotImplementedError(f"Unsupported static call signature {method}")
            callee = jvmc.Frame.from_method(bc.getmethod(method))
            params = method.extension.params
            operands = tuple(reversed([frame.stack.pop() for _ in params]))
            for i, operand in enumerate(operands):
                callee.locals[i] = operand
            frame.pc += 1
            state.frames.push(callee)
            if trace is not None:
                args = tuple(
                    observe(state.heap, v, t)
                    for v, t in zip(operands, params, strict=True)
                )
                trace.enter(pc.offset, method, args, state.heap)
            return pc, state
        case jvm.NewArray(type=jvm.Int(), dim=1):
            size = integer(frame.stack.pop())
            if size < 0:
                return pc, "negative array size"
            if size + (trace.allocated_cells if trace else 0) > MAX_ARRAY_CELLS:
                raise NotImplementedError("Bounded array allocation limit exceeded")
            if trace is not None:
                trace.allocated_cells += size
            frame.stack.push(state.heap.new(jvmc.HeapArray(jvm.Int(), [0] * size)))
        case (
            jvm.ArrayLength()
            | jvm.ArrayLoad(type=jvm.Int())
            | jvm.ArrayStore(type=jvm.Int())
        ):
            store = isinstance(opr, jvm.ArrayStore)
            value = integer(frame.stack.pop()) if store else None
            index = (
                None if isinstance(opr, jvm.ArrayLength) else integer(frame.stack.pop())
            )
            ref = frame.stack.pop()
            if not isinstance(ref, jvmc.StackReference):
                raise NotImplementedError("Expected an array reference")
            if ref.value == 0:
                return pc, "null pointer"
            array = state.heap[ref]
            if not isinstance(array, jvmc.HeapArray) or array.contains != jvm.Int():
                raise NotImplementedError("Only int arrays are supported")
            if index is None:
                frame.stack.push(jvmc.StackInt(len(array.values)))
            elif index < 0 or index >= len(array.values):
                return pc, "out of bounds"
            elif store:
                array.values[index] = value
            else:
                frame.stack.push(jvmc.StackInt(array.values[index]))
        case jvm.Return(type=t) if t in (None, jvm.Int(), jvm.Reference()):
            operand = frame.stack.pop() if t is not None else None
            declared = pc.method.extension.return_type
            if declared == jvm.Boolean():
                operand = jvmc.StackInt(integer(operand) & 1)
            value = (
                observe(state.heap, operand, declared)
                if trace and operand is not None
                else None
            )
            state.frames.pop()
            if not state.frames:
                if trace is not None:
                    trace.root_value = value
                return pc, "ok"
            if operand is not None:
                state.frames.peek().stack.push(operand)
            if trace is not None:
                trace.finish_call(value, state.heap)
            return pc, state
        case jvm.Get(static=True, field=field) if (
            field.extension.name == "$assertionsDisabled"
            and field.extension.type == jvm.Boolean()
        ):
            frame.stack.push(jvmc.StackInt(0))
        case jvm.New(classname=name) if name == _ASSERTION:
            frame.stack.push(state.heap.new(jvmc.HeapObject(name, {})))
        case jvm.Dup(words=1):
            value = frame.stack.pop()
            frame.stack.push(value).push(value)
        case jvm.InvokeSpecial(method=method) if method == _ASSERTION_INIT:
            receiver = frame.stack.pop()
            if not is_assertion(state.heap, receiver):
                raise NotImplementedError("Unsupported assertion constructor receiver")
        case jvm.Throw():
            receiver = frame.stack.pop()
            if is_assertion(state.heap, receiver):
                return pc, "assertion error"
            raise NotImplementedError("Unsupported thrown object")
        case _:
            raise NotImplementedError(f"Unsupported instruction {opr!r}")
    frame.pc += 1
    return pc, state


def initial(bc: jpamb.Bytecode, methodid: jvm.AbsMethodID, input: jpamb.Input):
    frame = jvmc.Frame.from_method(bc.getmethod(methodid))
    state = jvmc.State(jvmc.Heap(), jvmc.CallStack.from_frames([frame]))
    for i, v in enumerate(input.values):
        # Convert arbitrary values into local values
        match v:
            case jpamb.case.Boolean(value):
                frame.locals[i] = jvmc.StackInt(1 if value else 0)
            case jpamb.case.Int(value):
                frame.locals[i] = jvmc.StackInt(value)
            case jpamb.case.Array(contains=type, values=values):
                match type:
                    case jvm.Char():
                        ref = state.heap.new(
                            jvmc.HeapArray(type, [ord(a) for a in values])
                        )
                    case jvm.Int():
                        ref = state.heap.new(jvmc.HeapArray(type, [a for a in values]))
                frame.locals[i] = ref
            case jpamb.case.String(value=value):
                ref = state.heap.new(jvmc.HeapString(value))
                frame.locals[i] = ref
            case a:
                raise NotImplementedError(
                    f"Do not know how to convert values of type {a!r} to a local value"
                )

    return state


def execute_scalar(
    bc: ScalarBytecode,
    entry: jvm.AbsMethodID,
    arguments: tuple[int | bool | IntArray, ...],
    limit: int,
    *,
    heap_before: HeapPosition | None = None,
) -> ScalarExecution:
    """Execute supplied inputs with assertions enabled and one global instruction limit."""
    if not isinstance(bc, ScalarBytecode):
        raise TypeError("Scalar execution requires a checked ScalarBytecode snapshot")
    args = tuple(arguments)
    if len(args) != len(entry.extension.params):
        raise ValueError(f"Wrong number of arguments for {entry}")
    if type(limit) is not int or limit < 0:
        raise ValueError("Instruction limit must be a nonnegative integer")
    trace = CallTrace()
    outcome: int | str | IntArray | None = "step limit reached"
    diagnostic = None
    location = entry.encode()
    state = None
    initialized = False
    try:
        frame = jvmc.Frame.from_method(bc.getmethod(entry))
        state = jvmc.State(jvmc.Heap(), jvmc.CallStack.from_frames([frame]))
        trace.allocated_cells = initialize_arguments(
            frame, state.heap, args, entry.extension.params, heap_before
        )
        initialized = True
        for _ in range(limit):
            pc = state.frames.peek().pc
            location = pc.encode()
            if not trace.active:
                trace.entry_path.append(pc.offset)
            trace.steps += 1
            _, after = step(bc, state, trace=trace)
            if isinstance(after, str):
                if after == "ok":
                    outcome = trace.root_value
                else:
                    outcome = after
                    while trace.active:
                        trace.finish_call(outcome, state.heap)
                break
            state = after
    except NotImplementedError as exc:
        outcome = "unsupported"
        diagnostic = f"{location}: {exc}"
    record_type = ScalarExecution
    extra = {}
    if any(isinstance(a, IntArray) for a in args):
        record_type = ArrayExecution
        extra["arguments_after"] = (
            arguments_after(state.heap, args) if initialized else None
        )
    return record_type(
        bc.revision,
        entry.encode(),
        args,
        limit,
        trace.steps,
        outcome,
        tuple(trace.entry_path),
        tuple(trace.calls),
        diagnostic,
        heap_after=trace.heap_position(state.heap) if initialized else EMPTY_HEAP,
        **extra,
    )


def interpret():
    """The entry point for the interpreter"""

    methodid, input, max_steps = jpamb.getcase(
        "dynamic",
        "1.0",
        "Group 25",
        ["dynamic", "python"],
        for_science=True,
    )

    suite, eff = jpamb.setup()
    bc = jpamb.Bytecode(suite, eff, {})

    state = initial(bc, methodid, input)

    last = jpamb.emit_init(state)

    for x in range(max_steps):
        pc, state = step(bc, state)
        last = jpamb.emit_step(last, pc, state)

        if isinstance(state, str):
            break


def fuzz_input(rand: random.Random, methodid: jvm.AbsMethodID) -> jpamb.case.Input:
    input = []
    # 1. come up with possible inputs
    for p in methodid.extension.params:
        match p:
            case jvm.Int():
                input.append(jpamb.case.Int(rand.randint(-(1 << 31), (1 << 31) - 1)))
            case jvm.Boolean():
                input.append(jpamb.case.Boolean(1 == rand.randint(0, 1)))
            case a:
                raise NotImplementedError(
                    "Don't know how to create random values for {input}"
                )

    return jpamb.case.Input(input)


def analyse():
    """Run the same deterministic campaign as the incremental driver."""
    from campaign import Config, run_campaign
    from campaign_snapshot import Snapshot

    entry = jpamb.getmethodid(
        "dynamic", "1.0", "Group 25", ["dynamic", "python"], for_science=True
    )
    suite, _ = jpamb.setup()
    suffix = re.fullmatch(r".+Rev(\d+)", entry.extension.name)
    view = Snapshot.load(suite.decompiled_folder, int(suffix[1]) if suffix else None)
    key = view.logical.get(entry.encode())
    campaign = None
    if (
        key in view.methods
        and key not in view.unsupported
        and supports_signature(entry)
    ):
        campaign = run_campaign(view, key, Config())
    observed = set()
    if campaign is not None:
        for trial in campaign.trials:
            value = trial.execution.outcome
            observed.add(value if isinstance(value, str) else "ok")
    for query in jpamb.QUERIES:
        if query in observed:
            status = "found"
        elif campaign is None or not campaign.complete:
            status = "timeout"
        else:
            status = "not-found"
        print(f"{query};{status}")
