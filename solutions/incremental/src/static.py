import sys
from collections import deque
from collections.abc import Iterable
from dataclasses import dataclass, field

from abstractions import SignInterval, SignSet, flip, negate

import jpamb
import sexpr
from jpamb import jvm
from jvm.state import PC, Frame, StackInt


def empty(value) -> bool:
    match value:
        case Bot():
            return True
        case Ref(null=null, length=length):
            return not null and empty(length)
        case _:
            return value == type(value).bot()


def join(a, b):
    if empty(a):
        return b
    if empty(b) or type(a) is not type(b):
        return a if empty(b) else b
    return a | b


def widen(a, b, k):
    if empty(a):
        return b
    if empty(b) or type(a) is not type(b):
        return a if empty(b) else b
    return a.widen(b, k)


def leq(a, b) -> bool:
    if empty(a):
        return True
    if empty(b) or type(a) is not type(b):
        return False
    return a <= b


@dataclass(frozen=True)
class Ref:
    null: bool
    length: object

    def __str__(self):
        parts = (["null"] if self.null else []) + (
            [] if empty(self.length) else [f"len{self.length}"]
        )
        return "|".join(parts) or "bot"

    def __sexpr__(self):
        return str(self)

    def __le__(self, other):
        return (not self.null or other.null) and leq(self.length, other.length)

    def __or__(self, other):
        return Ref(self.null or other.null, join(self.length, other.length))

    def __and__(self, other):
        return Ref(self.null and other.null, self.length & other.length)

    def widen(self, other, k):
        return Ref(self.null or other.null, widen(self.length, other.length, k))


@dataclass(frozen=True)
class State(sexpr.AsSExpr):
    locals: tuple
    stack: tuple
    names: tuple = ()
    # (i, a) means local i is below the length of the array in local a
    bounds: frozenset = frozenset()

    def __post_init__(self):
        assert isinstance(self.locals, tuple)
        assert isinstance(self.stack, tuple)
        if len(self.names) != len(self.stack):
            names = (self.names + (-1,) * len(self.stack))[: len(self.stack)]
            object.__setattr__(self, "names", names)

    def __str__(self):
        return f"{', '.join(map(str, self.locals))}/{':'.join(map(str, self.stack))}"

    @classmethod
    def abstract(cls, frames: Iterable[Frame]):
        frames = list(frames)
        if not frames:
            return BOT
        locals = tuple(
            SignSet.abstract(
                f.locals.locals[i] for f in frames if f.locals.locals[i] is not None
            )
            for i in range(len(frames[0].locals.locals))
        )
        stack = tuple(
            SignSet.abstract(f.stack.operands[i] for f in frames)
            for i in range(len(frames[0].stack.operands))
        )
        return cls(locals, stack)

    def __contains__(self, frame: Frame) -> bool:
        return all(
            v is None or v in s for s, v in zip(self.locals, frame.locals.locals)
        ) and all(v in s for s, v in zip(self.stack, frame.stack.operands))

    def __le__(self, other):
        if isinstance(other, Bot):
            return False
        return (
            all(leq(s1, s2) for s1, s2 in zip(self.locals, other.locals))
            and all(leq(s1, s2) for s1, s2 in zip(self.stack, other.stack))
            and self.bounds >= other.bounds
        )

    def merge_names(self, other):
        return tuple(n1 if n1 == n2 else -1 for n1, n2 in zip(self.names, other.names))

    def __or__(self, other):
        if isinstance(other, Bot):
            return self
        assert isinstance(other, State), f"Expected State but got {other!r}"
        assert len(self.stack) == len(other.stack), "Stacks should be equal lenght"
        assert len(self.locals) == len(other.locals), "Locals should be equal lenght"

        return State(
            tuple(join(s1, s2) for s1, s2 in zip(self.locals, other.locals)),
            tuple(join(s1, s2) for s1, s2 in zip(self.stack, other.stack)),
            self.merge_names(other),
            self.bounds & other.bounds,
        )

    def widen(self, other, k):
        if isinstance(other, Bot):
            return self
        return State(
            tuple(widen(s1, s2, k) for s1, s2 in zip(self.locals, other.locals)),
            tuple(widen(s1, s2, k) for s1, s2 in zip(self.stack, other.stack)),
            self.merge_names(other),
            self.bounds & other.bounds,
        )

    def __and__(self, other):
        if isinstance(other, Bot):
            return other
        assert isinstance(other, State), f"Expected State but got {other!r}"
        assert len(self.stack) == len(other.stack), "Stacks should be equal lenght"
        assert len(self.locals) == len(other.locals), "Locals should be equal lenght"

        return State(
            tuple(s1 & s2 for s1, s2 in zip(self.locals, other.locals)),
            tuple(s1 & s2 for s1, s2 in zip(self.stack, other.stack)),
            self.merge_names(other),
            self.bounds | other.bounds,
        )

    def push(self, value, name=-1):
        return State(
            self.locals, self.stack + (value,), self.names + (name,), self.bounds
        )

    def pop(self, number=1):
        n = len(self.stack) - number
        return self.stack[n:], State(
            self.locals, self.stack[:n], self.names[:n], self.bounds
        )

    def load(self, index):
        return self.locals[index]

    def store(self, index, value):
        return State(
            tuple(self.locals[:index]) + (value,) + tuple(self.locals[index + 1 :]),
            self.stack,
            tuple(-1 if n in (index, ("len", index)) else n for n in self.names),
            frozenset(b for b in self.bounds if index not in b),
        )

    def narrow(self, index, value):
        if not isinstance(index, int) or index < 0:
            return self
        return State(
            tuple(self.locals[:index]) + (value,) + tuple(self.locals[index + 1 :]),
            tuple(value if n == index else v for v, n in zip(self.stack, self.names)),
            self.names,
            self.bounds,
        )

    def bound(self, index, array):
        return State(
            self.locals, self.stack, self.names, self.bounds | {(index, array)}
        )


@dataclass(frozen=True)
class Bot:
    def __str__(self):
        return "bot"

    def __contains__(self, frame: Frame) -> bool:
        return False

    def __le__(self, other):
        return True

    def __or__(self, other):
        return other

    def widen(self, other, k):
        return other

    def __and__(self, other):
        return self


BOT = Bot()


def const(domain, v: int):
    return domain.abstract([StackInt(v)])


def span(domain, low: int, high: int):
    return domain.abstract([StackInt(low), StackInt(0), StackInt(high)])


def top(domain, type: jvm.Type):
    match type:
        case jvm.Int():
            return domain.top()
        case jvm.Boolean():
            return span(domain, 0, 1)
        case jvm.Char():
            return span(domain, 0, 65535)
        case jvm.Short():
            return span(domain, -32768, 32767)
        case jvm.Byte():
            return span(domain, -128, 127)
        case _:
            return Ref(False, span(domain, 0, 2**31 - 1))


def drop(state: State, n: int) -> State:
    return state.pop(n)[1]


def jump(pc: PC, target: int) -> Iterable[str]:
    if target <= pc.offset:
        yield "*"


def branch(pc: PC, target: int, res: bool, state: State):
    if res:
        yield from jump(pc, target)
        yield (pc % target, state)
    else:
        yield (pc + 1, state)


def below_length(name1, name2, op, res):
    if not res:
        op = negate(op)
    match name1, name2, op:
        case int(i), ("len", a), jvm.CmpOpr.Lt if i >= 0:
            return (i, a)
        case ("len", a), int(i), jvm.CmpOpr.Gt if i >= 0:
            return (i, a)
    return None


def access(domain, ref: Ref, index, bounded=False) -> Iterable[str]:
    if ref.null:
        yield "null pointer"
    if empty(ref.length):
        return
    zero = const(domain, 0)
    if True in index.compare(zero, jvm.CmpOpr.Lt) or (
        not bounded and True in index.compare(ref.length, jvm.CmpOpr.Ge)
    ):
        yield "out of bounds"


def inside(domain, ref: Ref, index):
    if empty(ref.length):
        return domain.bot()
    index = index.narrow(const(domain, 0), jvm.CmpOpr.Ge, True)
    return index.narrow(ref.length, jvm.CmpOpr.Lt, True)


def manystep(
    bc: jpamb.Bytecode,
    pc: PC,
    state: State,
    domain=SignSet,
) -> Iterable[tuple[PC, object] | str]:
    opr = bc[pc]
    match opr:
        case jvm.Get(static=True, field=field):
            # Hack - Only handle the assertion case
            assert field.extension.name == "$assertionsDisabled"

            # Hack - Assuming assertions are never disabled
            va = const(domain, 0)

            yield (pc + 1, state.push(va))

        case jvm.Push(type=jvm.Reference()):
            yield (pc + 1, state.push(Ref(True, domain.bot())))

        case jvm.Push(type=jvm.Object() as type):
            yield (pc + 1, state.push(top(domain, type)))

        case jvm.Push(value=v):
            yield (pc + 1, state.push(const(domain, v)))

        case jvm.Ifz(condition=op, target=target):
            name = state.names[-1]
            [val], after = state.pop(1)

            if isinstance(val, Ref):
                jump_if_null = op in (jvm.CmpOpr.Eq, jvm.CmpOpr.Is)
                cases = []
                if val.null:
                    cases.append((jump_if_null, Ref(True, domain.bot())))
                if not empty(val.length):
                    cases.append((not jump_if_null, Ref(False, val.length)))
            else:
                zero = const(domain, 0)
                cases = [
                    (res, val.narrow(zero, op, res)) for res in val.compare(zero, op)
                ]

            for res, va in cases:
                if not empty(va):
                    yield from branch(pc, target, res, after.narrow(name, va))

        case jvm.If(condition=op, target=target):
            name1, name2 = state.names[-2], state.names[-1]
            [v1, v2], after = state.pop(2)

            if isinstance(v1, Ref) or isinstance(v2, Ref):
                cases = [(True, v1, v2), (False, v1, v2)]
            else:
                cases = [
                    (res, v1.narrow(v2, op, res), v2.narrow(v1, flip(op), res))
                    for res in v1.compare(v2, op)
                ]

            for res, va1, va2 in cases:
                if not empty(va1) and not empty(va2):
                    narrowed = after.narrow(name1, va1).narrow(name2, va2)
                    if b := below_length(name1, name2, op, res):
                        narrowed = narrowed.bound(*b)
                    yield from branch(pc, target, res, narrowed)

        case jvm.Load(index=i):
            yield (pc + 1, state.push(state.load(i), i))

        case jvm.Store(index=i):
            [va], after = state.pop(1)
            yield (pc + 1, after.store(i, va))

        case jvm.Incr(index=i, amount=amount):
            va, _ = state.load(i).arithmetic(const(domain, amount), jvm.BinaryOpr.Add)
            yield (pc + 1, state.store(i, va))

        case jvm.Dup(words=words):
            yield (
                pc + 1,
                State(
                    state.locals,
                    state.stack + state.stack[-words:],
                    state.names + state.names[-words:],
                    state.bounds,
                ),
            )

        case jvm.Goto(target=t):
            yield from jump(pc, t)
            yield (pc % t, state)

        case jvm.Binary(operant=op):
            [v1, v2], after = state.pop(2)
            va, errors = v1.arithmetic(v2, op)
            yield from errors
            if not empty(va):
                yield (pc + 1, after.push(va))

        case jvm.Negate():
            [va], after = state.pop(1)
            va, _ = const(domain, 0).arithmetic(va, jvm.BinaryOpr.Sub)
            yield (pc + 1, after.push(va))

        case jvm.Cast(to_=type):
            [va], after = state.pop(1)
            limit = top(domain, type)
            if domain is SignSet or not va <= limit:
                va = limit
            yield (pc + 1, after.push(va))

        case jvm.New(classname=jvm.ClassName("java.lang.AssertionError")):
            # Hack -- if we create an assertion error, we probably also throw it.
            yield "assertion error"

        case jvm.NewArray(dim=1):
            [count], after = state.pop(1)
            if True in count.compare(const(domain, 0), jvm.CmpOpr.Lt):
                yield "negative array size"
            length = count.narrow(const(domain, 0), jvm.CmpOpr.Ge, True)
            if not empty(length):
                yield (pc + 1, after.push(Ref(False, length)))

        case jvm.ArrayLength():
            name = state.names[-1]
            [ref], after = state.pop(1)
            if ref.null:
                yield "null pointer"
            if not empty(ref.length):
                length_name = ("len", name) if name >= 0 else -1
                yield (pc + 1, after.push(ref.length, length_name))

        case jvm.ArrayLoad(type=type):
            name, index_name = state.names[-2], state.names[-1]
            [ref, index], after = state.pop(2)
            yield from access(domain, ref, index, (index_name, name) in state.bounds)
            if not empty(inside(domain, ref, index)):
                after = after.narrow(name, Ref(False, ref.length))
                yield (pc + 1, after.push(top(domain, type)))

        case jvm.ArrayStore():
            name, index_name = state.names[-3], state.names[-2]
            [ref, index, _va], after = state.pop(3)
            yield from access(domain, ref, index, (index_name, name) in state.bounds)
            if not empty(inside(domain, ref, index)):
                yield (pc + 1, after.narrow(name, Ref(False, ref.length)))

        case jvm.InvokeSpecial(method=method):
            yield (pc + 1, drop(state, len(method.extension.params) + 1))

        case jvm.InvokeVirtual(method=method):
            assert method.extension.name == "equals", f"unhandled virtual {method}"
            n = len(method.extension.params)
            ref = state.stack[-n - 1]
            if ref.null:
                yield "null pointer"
            if not empty(ref.length):
                yield (pc + 1, drop(state, n + 1).push(span(domain, 0, 1)))

        case opr:
            raise NotImplementedError(f"unhandled {opr}")


def initialstate(
    bc: jpamb.Bytecode,
    methodid: jvm.AbsMethodID,
    inputs: jpamb.Input | None,
    domain=SignSet,
) -> dict[PC, State]:
    method = bc.getmethod(methodid)
    locals = [domain.bot()] * method.max_locals

    if inputs is None:
        for i, p in enumerate(methodid.extension.params):
            locals[i] = top(domain, p)
    else:
        for i, x in enumerate(inputs.values):
            match x:
                case jpamb.case.Boolean(value=value):
                    locals[i] = const(domain, int(value))
                case jpamb.case.Int(value=value):
                    locals[i] = const(domain, value)
                case jpamb.case.Char(value=value):
                    locals[i] = const(domain, ord(value))
                case jpamb.case.Array(values=values):
                    locals[i] = Ref(False, const(domain, len(values)))
                case jpamb.case.String(value=value):
                    locals[i] = Ref(False, const(domain, len(value)))
                case _:
                    raise NotImplementedError(f"Unsupported value {x!r}")

    state = State(tuple(locals), ())
    return {PC(methodid, 0): state}


@dataclass
class AbstractInterpreter:
    bc: jpamb.Bytecode
    worklist: deque[PC]
    states: dict[PC, State]
    entry: jvm.AbsMethodID
    domain: type = SignSet
    callers: dict[jvm.AbsMethodID, set[PC]] = field(default_factory=dict)
    returns: dict[jvm.AbsMethodID, object] = field(default_factory=dict)
    exits: dict[jvm.AbsMethodID, set[PC]] = field(default_factory=dict)
    edges: dict[PC, set[PC]] = field(default_factory=dict)
    finals: dict[PC, set[str]] = field(default_factory=dict)
    seen: set[PC] = field(default_factory=set)
    constants: dict[jvm.AbsMethodID, list[int]] = field(default_factory=dict)
    summary_of: object = None

    @staticmethod
    def initial(bc: jpamb.Bytecode, methodid: jvm.AbsMethodID, inputs, domain=SignSet):
        states = initialstate(bc, methodid, inputs, domain)
        worklist = deque(states.keys())

        return AbstractInterpreter(bc, worklist, states, methodid, domain)

    def k(self, method: jvm.AbsMethodID) -> list[int]:
        if method not in self.constants:
            self.constants[method] = sorted(
                {
                    op.value
                    for op in self.bc.getmethod(method).opcodes
                    if isinstance(op, jvm.Push) and isinstance(op.value, int)
                }
            )
        return self.constants[method]

    def join(self, source: PC, pc: PC, state: State):
        self.edges.setdefault(source, set()).add(pc)
        before = self.states.get(pc, BOT)
        if pc.offset == 0 or (
            pc.method == source.method and pc.offset <= source.offset
        ):
            after = before.widen(state, self.k(pc.method))
        else:
            after = before | state
        if after != before:
            self.states[pc] = after
            if pc not in self.worklist:
                self.worklist.append(pc)

    def resume(self, caller: PC):
        method = self.bc[caller].method
        after = drop(self.states[caller], len(method.extension.params))
        if self.returns[method] is not None:
            after = after.push(self.returns[method])
        for pc in self.exits.get(method, ()):
            self.edges.setdefault(pc, set()).add(caller + 1)
        self.join(caller, caller + 1, after)

    def step(self) -> tuple[PC, set[str]]:
        pc = min(self.worklist, key=lambda p: (p in self.seen, p.offset))
        self.worklist.remove(pc)
        self.seen.add(pc)
        state = self.states[pc]

        print(f"Stepping {pc}:\n > {self.bc[pc]}", file=sys.stderr)

        finals = set()

        match self.bc[pc]:
            case jvm.InvokeStatic(method=method) if self.summary_of is not None:
                summary = self.summary_of(method)
                if summary is None:
                    raise NotImplementedError(f"no summary for {method}")
                finals.update(summary.outcomes - {"ok"})
                if "ok" in summary.outcomes:
                    after = drop(state, len(method.extension.params))
                    if summary.returns is not None:
                        after = after.push(summary.returns)
                    self.join(pc, pc + 1, after)

            case jvm.InvokeStatic(method=method):
                n = len(method.extension.params)
                callee = self.bc.getmethod(method)
                args = state.stack[len(state.stack) - n :]
                locals = args + (self.domain.bot(),) * (callee.max_locals - n)
                self.callers.setdefault(method, set()).add(pc)
                self.join(pc, PC(method, 0), State(locals, ()))
                if method in self.returns:
                    self.resume(pc)

            case jvm.Return(type=type):
                self.exits.setdefault(pc.method, set()).add(pc)
                if pc.method == self.entry:
                    finals.add("ok")
                if type is None:
                    self.returns[pc.method] = None
                else:
                    before = self.returns.get(pc.method) or BOT
                    self.returns[pc.method] = widen(
                        before, state.stack[-1], self.k(pc.method)
                    )
                for caller in self.callers.get(pc.method, ()):
                    self.resume(caller)

            case _:
                for res in manystep(self.bc, pc, state, self.domain):
                    if isinstance(res, str):
                        finals.add(res)
                    else:
                        self.join(pc, *res)

        if finals:
            self.finals.setdefault(pc, set()).update(finals)

        return pc, finals

    def stuck(self) -> bool:
        reaches = {pc for pc, fs in self.finals.items() if fs - {"*"}}
        before = {}
        for pc, targets in self.edges.items():
            for target in targets:
                before.setdefault(target, set()).add(pc)
        todo = list(reaches)
        while todo:
            for pc in before.get(todo.pop(), ()):
                if pc not in reaches:
                    reaches.add(pc)
                    todo.append(pc)
        return any(pc not in reaches for pc in self.states)


@dataclass(frozen=True)
class Summary:
    returns: object
    outcomes: frozenset[str]

    def value(self) -> dict:
        match self.returns:
            case SignInterval(sign=sign, interval=interval):
                returns = {
                    "signs": sorted(sign.signs),
                    "interval": [interval.low(), interval.high()],
                }
            case Ref(null=null, length=length):
                returns = {
                    "nullable": null,
                    "length": [length.interval.low(), length.interval.high()],
                    "length_signs": sorted(length.sign.signs),
                }
            case _:
                returns = "void" if "ok" in self.outcomes else "no normal return"
        return {"returns": returns, "outcomes": sorted(self.outcomes)}


EMPTY = Summary(None, frozenset())


def summarize(bc, method, summary_of, previous, *, nullable_arrays, stuck, step_limit):
    ai = AbstractInterpreter.initial(bc, method, None, SignInterval)
    ai.summary_of = summary_of
    if nullable_arrays:
        pc = ai.worklist[0]
        state = ai.states[pc]
        for i, param in enumerate(method.extension.params):
            if isinstance(param, jvm.Array):
                state = state.store(i, Ref(True, state.locals[i].length))
        ai.states[pc] = state

    outcomes = set(previous.outcomes)
    for _ in range(step_limit):
        if not ai.worklist:
            break
        outcomes.update(ai.step()[1])
    if ai.worklist:
        raise NotImplementedError(f"step limit reached in {method}")
    if stuck and ai.stuck():
        outcomes.add("*")

    returns = ai.returns.get(method)
    if returns is not None and previous.returns is not None:
        returns = widen(previous.returns, returns, ai.k(method))
    return Summary(returns or previous.returns, frozenset(outcomes))


def summarize_component(
    bc, component, summary_of, *, nullable_arrays=False, step_limit=100_000
):
    """Summaries of methods that call each other, or None for all if one fails."""
    current = dict.fromkeys(component, EMPTY)

    def lookup(method):
        return current[method] if method in current else summary_of(method)

    recursive = len(component) > 1 or any(
        isinstance(op, jvm.InvokeStatic) and op.method == component[0]
        for op in bc.getmethod(component[0]).opcodes
    )
    stuck = not recursive
    try:
        while True:
            new = {}
            for m in component:
                new[m] = summarize(
                    bc,
                    m,
                    lookup,
                    current[m],
                    nullable_arrays=nullable_arrays,
                    stuck=stuck,
                    step_limit=step_limit,
                )
            if not recursive:
                return new
            if new != current:
                current = new
            elif stuck:
                return current
            else:
                stuck = True
    except NotImplementedError:
        return dict.fromkeys(component)


def interpret():
    """The static analysis"""
    methodid, input, steps = jpamb.getcase(
        "static",
        "1.0",
        "Group 25",
        ["static", "python"],
        for_science=True,
    )
    suite, eff = jpamb.setup()
    bc = jpamb.Bytecode(suite, eff, {})

    ai = AbstractInterpreter.initial(bc, methodid, input)

    x = jpamb.emit_init(ai.states)
    found = set()

    while steps > 0 and ai.worklist:
        pc, final = ai.step()
        x = jpamb.emit_step(x, pc, ai.states, depth=1)
        steps -= 1
        for f in sorted(final - found)[:steps]:
            jpamb.emit_step(x, pc, f, depth=1)
            found.add(f)
            steps -= 1


def analyse():
    """The static analysis"""

    methodid = jpamb.getmethodid(
        "static",
        "1.0",
        "Group 25",
        ["static", "python"],
        for_science=True,
    )

    suite, eff = jpamb.setup()
    bc = jpamb.Bytecode(suite, eff, {})

    steps = 100_000

    ai = AbstractInterpreter.initial(bc, methodid, None, SignInterval)

    final = set()
    while steps > 0 and ai.worklist:
        _pc, finals = ai.step()
        final |= finals
        steps -= 1

    if ai.worklist:
        final = set(jpamb.QUERIES)
    else:
        if ai.stuck():
            final.add("*")

    for f in jpamb.QUERIES:
        if f not in final:
            print(f"{f};no")
        else:
            print(f"{f};maybe")
