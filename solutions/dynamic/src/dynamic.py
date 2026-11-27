import operator
import random
import sys

from recorded_calls import int_arguments
from scalar_execution import CallTrace, ScalarBytecode, ScalarExecution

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
        case jvm.Load(type=jvm.Int(), index=i):
            frame.stack.push(frame.locals[i])
        case jvm.Store(type=jvm.Int(), index=i):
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
            right = integer(frame.stack.pop()) if isinstance(opr, jvm.If) else 0
            left = integer(frame.stack.pop())
            if compare(op, left, right):
                frame.pc = pc % target
                return pc, state
        case jvm.Goto(target=target):
            frame.pc = pc % target
            return pc, state
        case jvm.InvokeStatic(method=method):
            if any(
                t not in (jvm.Int(), jvm.Boolean()) for t in method.extension.params
            ) or method.extension.return_type not in (None, jvm.Int(), jvm.Boolean()):
                raise NotImplementedError(f"Unsupported static call signature {method}")
            callee = jvmc.Frame.from_method(bc.getmethod(method))
            count = len(method.extension.params)
            args = tuple(reversed([integer(frame.stack.pop()) for _ in range(count)]))
            for i, arg in enumerate(args):
                callee.locals[i] = jvmc.StackInt(arg)
            frame.pc += 1
            state.frames.push(callee)
            if trace is not None:
                typed = tuple(
                    bool(a & 1) if t == jvm.Boolean() else a
                    for a, t in zip(args, method.extension.params, strict=True)
                )
                trace.enter(pc.offset, method, typed)
            return pc, state
        case jvm.Return(type=t) if t in (None, jvm.Int()):
            value = integer(frame.stack.pop()) if t is not None else None
            if value is not None and pc.method.extension.return_type == jvm.Boolean():
                value = bool(value & 1)
            state.frames.pop()
            if not state.frames:
                if trace is not None:
                    trace.root_value = value
                return pc, "ok"
            if value is not None:
                state.frames.peek().stack.push(jvmc.StackInt(int(value)))
            if trace is not None:
                trace.finish_call(value)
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
    bc: ScalarBytecode, entry: jvm.AbsMethodID, arguments: tuple[int, ...], limit: int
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
    outcome: int | str | None = "step limit reached"
    diagnostic = None
    location = entry.encode()
    try:
        inputs = []
        for arg, param in zip(args, entry.extension.params, strict=True):
            if param == jvm.Boolean():
                if type(arg) is not bool:
                    raise ValueError("Expected a boolean argument")
                inputs.append(jpamb.case.Boolean(arg))
            elif param == jvm.Int():
                int_arguments((arg,))
                inputs.append(jpamb.case.Int(arg))
            else:
                raise NotImplementedError(f"Unsupported scalar parameter {param}")
        state = initial(bc, entry, jpamb.Input(tuple(inputs)))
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
                        trace.finish_call(outcome)
                break
            state = after
    except NotImplementedError as exc:
        outcome = "unsupported"
        diagnostic = f"{location}: {exc}"
    return ScalarExecution(
        bc.revision,
        entry.encode(),
        args,
        limit,
        trace.steps,
        outcome,
        tuple(trace.entry_path),
        tuple(trace.calls),
        diagnostic,
    )


def interpret():
    """The entry point for the interpreter"""

    methodid, input, max_steps = jpamb.getcase(
        "dynamic",
        "1.0",
        "The Rice Theorem Cookers",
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
    from campaign import Config, run_campaign, supports_signature
    from invalidation import Snapshot

    entry = jpamb.getmethodid(
        "dynamic", "1.0", "Group 25", ["dynamic", "python"], for_science=True
    )
    suite, _ = jpamb.setup()
    view = Snapshot.load(suite.decompiled_folder)
    key = entry.encode()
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
