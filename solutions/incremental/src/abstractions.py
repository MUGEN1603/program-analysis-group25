import math
from abc import ABC, abstractmethod
from collections.abc import Iterable
from dataclasses import dataclass
from typing import Literal, Self

import jvm
import jvm.state as jvms

MIN = -(2**31)
MAX = 2**31 - 1


class Poset(ABC):
    @abstractmethod
    def __eq__(self, other: Self) -> bool: ...

    @abstractmethod
    def __lt__(self, other: Self) -> bool: ...

    def __le__(self, other: Self) -> bool:
        return self == other or self < other

    @abstractmethod
    def __gt__(self, other: Self) -> bool: ...

    def __ge__(self, other: Self) -> bool:
        return self == other or self > other


def is_reflexive(a: Poset):
    # Checking if the relation is reflexive (a == a)
    assert a == a, f"Reflexivity check failed: Element {a} is not related to itself."  # noqa: PLR0124


def is_antisymmetric(a: Poset, b: Poset):
    if a != b:
        # Checking that if a <= b and b <= a, then a must equal b
        assert not (a <= b <= a), (
            f"Antisymmetry violation: Found elements where {a} <= {b} and {b} <= {a}, "
            f"but {a} != {b}."
        )


def is_transitive(a: Poset, b: Poset, c: Poset):
    if a <= b <= c:
        # Checking that if a <= b and b <= c, then a <= c
        assert a <= c, (
            f"Transitivity violation: Found path {a} <= {b} and {b} <= {c}, "
            f"but {a} is not related to {c}."
        )


def is_poset(a: Poset, b: Poset, c: Poset):
    for x in [a, b, c]:
        is_reflexive(x)

    for x in [b, c]:
        is_antisymmetric(a, x)

    is_transitive(a, b, c)


class Lattice(Poset):
    @classmethod
    @abstractmethod
    def top(cls) -> Self:
        raise NotImplementedError(f"top: {cls}")

    @classmethod
    def bot(cls) -> Self:
        return cls.abstract([])

    @abstractmethod
    def __or__(self, other: Self) -> Self: ...

    @abstractmethod
    def __and__(self, other: Self) -> Self: ...


def is_lattice_identities(a: Lattice):
    # Top element identity checks
    assert (a | a.top()) == a.top(), (
        f"Top identity fail: ({a} | {a.top()}) -> {a | a.top()} != {a.top()}"
    )
    assert (a.top() | a) == a.top(), (
        f"Top identity fail (commute): ({a.top()} | {a}) != {a.top()}"
    )
    assert (a & a.top()) == a, f"Top identity fail (meet): ({a} & {a.top()}) != {a}"
    assert (a.top() & a) == a, (
        f"Top identity fail (meet commute): ({a.top()} & {a}) != {a}"
    )

    # Bottom element identity checks
    assert (a & a.bot()) == a.bot(), (
        f"Bottom identity fail: ({a} & {a.bot()}) != {a.bot()}"
    )
    assert (a.bot() & a) == a.bot(), (
        f"Bottom identity fail (commute): ({a.bot()} & {a}) != {a.bot()}"
    )
    assert (a.bot() | a) == a, f"Bottom identity fail (join): ({a.bot()} | {a}) != {a}"
    assert (a | a.bot()) == a, (
        f"Bottom identity fail (join commute): ({a} | {a.bot()}) != {a}"
    )


def is_lattice(a: Lattice, b: Lattice, c: Lattice):
    for x in [a, b, c]:
        is_lattice_identities(x)

    if not (a | b <= c):
        # Calculate values for the error message
        assert not (a <= c and b <= c), (
            f"Upper bound check failed: ({a} | {b}) -> {a | b} is not <= {c}. "
            f"Check individual bounds: {a <= c=}, {b <= c=}."
        )

    if not (c <= a & b):
        # Calculate values for the error message
        assert not (c <= a and c <= b), (
            f"Lower bound check failed: {c} is not <= ({a} & {b}) -> {a & b}. "
            f"Check individual bounds: {c <= a=}, {c <= b=}."
        )


class Abstraction(ABC):
    @classmethod
    @abstractmethod
    def abstract(cls, values: Iterable[jvms.StackValue]) -> Self:
        raise NotImplementedError(f"abstract: {cls}")

    @abstractmethod
    def __contains__(self, value: jvms.StackValue) -> bool: ...


def is_galoi(a: set[jvms.StackValue], b: Abstraction):
    alpha_a = b.abstract(a)

    for value in a:
        assert value in alpha_a, f"{value} not in {a}"

    if alpha_a <= b:
        for value in a:
            assert value in b, f"{value} not in {b}"


type Sign = Literal[-1, 0, 1]


def compare(opr: jvm.CmpOpr, a: int, b: int) -> bool:
    """Compare integer representatives, treating identity as equality."""
    match opr:
        case jvm.CmpOpr.Eq | jvm.CmpOpr.Is:
            return a == b
        case jvm.CmpOpr.Ne | jvm.CmpOpr.IsNot:
            return a != b
        case jvm.CmpOpr.Lt:
            return a < b
        case jvm.CmpOpr.Le:
            return a <= b
        case jvm.CmpOpr.Gt:
            return a > b
        case jvm.CmpOpr.Ge:
            return a >= b


def negate(opr: jvm.CmpOpr) -> jvm.CmpOpr:
    match opr:
        case jvm.CmpOpr.Eq:
            return jvm.CmpOpr.Ne
        case jvm.CmpOpr.Ne:
            return jvm.CmpOpr.Eq
        case jvm.CmpOpr.Is:
            return jvm.CmpOpr.IsNot
        case jvm.CmpOpr.IsNot:
            return jvm.CmpOpr.Is
        case jvm.CmpOpr.Lt:
            return jvm.CmpOpr.Ge
        case jvm.CmpOpr.Le:
            return jvm.CmpOpr.Gt
        case jvm.CmpOpr.Gt:
            return jvm.CmpOpr.Le
        case jvm.CmpOpr.Ge:
            return jvm.CmpOpr.Lt


def flip(opr: jvm.CmpOpr) -> jvm.CmpOpr:
    match opr:
        case jvm.CmpOpr.Lt:
            return jvm.CmpOpr.Gt
        case jvm.CmpOpr.Le:
            return jvm.CmpOpr.Ge
        case jvm.CmpOpr.Gt:
            return jvm.CmpOpr.Lt
        case jvm.CmpOpr.Ge:
            return jvm.CmpOpr.Le
        case _:
            return opr


def to_sign(value: jvms.StackValue) -> Sign:
    match value:
        case jvms.StackInt(v):
            return (v > 0) - (v < 0)
        case a:
            raise NotImplementedError(f"Unsupported value {value!r}")


@dataclass(frozen=True, order=True)
class SignSet(Abstraction, Lattice):
    signs: frozenset[Sign]

    def __str__(self):
        return f"{{{''.join(z for z, b in zip('-0+', [-1, 0, 1]) if b in self.signs)}}}"

    def __sexpr__(self):
        return str(self)

    @classmethod
    def from_sign(cls, code):
        return cls(frozenset(b for z, b in zip("-0+", [-1, 0, 1]) if z in code))

    @classmethod
    def abstract(cls, values: Iterable[jvms.StackValue]) -> Self:
        signs = set()
        for value in values:
            signs.add(to_sign(value))
        return cls(frozenset(signs))

    def __contains__(self, value: jvms.StackValue) -> bool:
        return to_sign(value) in self.signs

    @classmethod
    def top(cls) -> bool:
        return cls(frozenset([-1, 0, 1]))

    def __or__(self, other: "SignSet") -> "SignSet":
        if not isinstance(other, SignSet):
            return NotImplemented

        return SignSet(self.signs | other.signs)

    def widen(self, other: "SignSet", k: Iterable[int]) -> "SignSet":
        return self | other

    def __and__(self, other: "SignSet") -> "SignSet":
        if not isinstance(other, SignSet):
            return NotImplemented

        return SignSet(self.signs & other.signs)

    def arithmetic(
        self, other: "SignSet", opr: jvm.BinaryOpr
    ) -> tuple["SignSet", set[str]]:
        match opr:
            case jvm.BinaryOpr.Add:
                output = set()
                if 1 in self.signs:
                    output.add(1)
                    if -1 in other.signs:
                        output.update([0, -1])
                    if 1 in other.signs:
                        output.add(-1)  # wraps past MAX

                if -1 in self.signs:
                    output.add(-1)
                    if 1 in other.signs:
                        output.update([0, 1])
                    if -1 in other.signs:
                        output.update([0, 1])  # wraps past MIN

                if 0 in self.signs:
                    output.update(other.signs)

                return (SignSet(output), set())
            case jvm.BinaryOpr.Sub:
                negated = {-y for y in other.signs}
                if -1 in other.signs:
                    negated.add(-1)  # -MIN is MIN
                return self.arithmetic(SignSet(frozenset(negated)), jvm.BinaryOpr.Add)
            case jvm.BinaryOpr.Mul:
                output = set()
                for x in self.signs:
                    for y in other.signs:
                        # a product of non-zeros can wrap to anything, even 0
                        output.update([0] if x * y == 0 else [-1, 0, 1])
                return (SignSet(frozenset(output)), set())
            case jvm.BinaryOpr.Div | jvm.BinaryOpr.Rem:
                output = set()
                errors = set()
                for x in self.signs:
                    for y in other.signs:
                        if y == 0:
                            errors.add("divide by zero")
                        elif x == 0:
                            output.add(0)
                        elif opr == jvm.BinaryOpr.Div:
                            output.update([0, x * y])
                            if x == y == -1:
                                output.add(-1)  # MIN / -1 is MIN
                        else:
                            output.update([0, x])
                return (SignSet(frozenset(output)), errors)
            case _:
                raise NotImplementedError(f"TODO: {opr}")

    def compare(self, other: "SignSet", opr: jvm.CmpOpr) -> Iterable[bool]:
        cases = set()
        for x in self.signs:
            for y in other.signs:
                if x == y != 0:
                    cases.update([True, False])
                else:
                    cases.add(compare(opr, x, y))
        return cases

    def narrow(self, other: "SignSet", opr: jvm.CmpOpr, outcome: bool) -> "SignSet":
        return SignSet(
            frozenset(
                s
                for s in self.signs
                if outcome in SignSet(frozenset([s])).compare(other, opr)
            )
        )


from collections.abc import Iterable
from dataclasses import dataclass
from typing import Self


@dataclass(frozen=True)
class Interval(Abstraction, Lattice):
    min: int | None
    max: int | None

    def __post_init__(self):
        # None means the int limit, so each interval has one representation
        if self.min is not None and self.min <= MIN:
            object.__setattr__(self, "min", None)
        if self.max is not None and self.max >= MAX:
            object.__setattr__(self, "max", None)

    def __str__(self):
        if self.is_empty():
            return "bot"
        return f"{self.min if self.min is not None else '-inf'}:{self.max if self.max is not None else 'inf'}"

    def __sexpr__(self):
        return str(self)

    def low(self):
        return MIN if self.min is None else self.min

    def high(self):
        return MAX if self.max is None else self.max

    def is_empty(self):
        return self.low() > self.high()

    @classmethod
    def make(cls, low, high) -> Self:
        low, high = max(low, MIN), min(high, MAX)
        if low > high:
            return cls.bot()
        return cls(low, high)

    @classmethod
    def abstract(cls, values: Iterable[jvms.StackValue]) -> Self:
        ints = [v.value for v in values]
        if not ints:
            return cls(1, 0)
        return cls(min(ints), max(ints))

    def __contains__(self, value: jvms.StackValue) -> bool:
        match value:
            case jvms.StackInt(v):
                return self.low() <= v <= self.high()
            case a:
                raise NotImplementedError(f"Unsupported value {a!r}")

    @classmethod
    def top(cls) -> Self:
        return cls(None, None)

    def __or__(self, other: "Interval") -> "Interval":
        if self.is_empty():
            return other
        if other.is_empty():
            return self
        return Interval.make(
            min(self.low(), other.low()), max(self.high(), other.high())
        )

    def __and__(self, other: "Interval") -> "Interval":
        return Interval.make(
            max(self.low(), other.low()), min(self.high(), other.high())
        )

    def widen(self, other: "Interval", k: Iterable[int]) -> "Interval":
        if self.is_empty():
            return other
        if other.is_empty():
            return self
        low, high = self.low(), self.high()
        if other.low() < low:
            low = max([x for x in k if x <= other.low()], default=-math.inf)
        if other.high() > high:
            high = min([x for x in k if x >= other.high()], default=math.inf)
        return Interval.make(low, high)

    def within(self, other: "Interval") -> bool:
        return self.is_empty() or (
            other.low() <= self.low() and self.high() <= other.high()
        )

    def __lt__(self, other: "Interval") -> bool:
        return self.within(other) and self != other

    def __gt__(self, other: "Interval") -> bool:
        return other.within(self) and self != other

    def narrow(self, other: "Interval", opr: jvm.CmpOpr, outcome: bool) -> "Interval":
        if other.is_empty():
            return Interval.bot()
        if not outcome:
            opr = negate(opr)
        match opr:
            case jvm.CmpOpr.Lt:
                return self & Interval.make(-math.inf, other.high() - 1)
            case jvm.CmpOpr.Le:
                return self & Interval.make(-math.inf, other.high())
            case jvm.CmpOpr.Gt:
                return self & Interval.make(other.low() + 1, math.inf)
            case jvm.CmpOpr.Ge:
                return self & Interval.make(other.low(), math.inf)
            case jvm.CmpOpr.Eq | jvm.CmpOpr.Is:
                return self & other
            case jvm.CmpOpr.Ne | jvm.CmpOpr.IsNot:
                if other.low() == other.high():
                    c = other.low()
                    if self.low() == c:
                        return Interval.make(c + 1, self.high())
                    if self.high() == c:
                        return Interval.make(self.low(), c - 1)
                return self

    def parts(self):
        output = []
        if self.low() <= -1:
            output.append((self.low(), min(self.high(), -1)))
        if self.high() >= 1:
            output.append((max(self.low(), 1), self.high()))
        return output

    def arithmetic(
        self, other: "Interval", opr: jvm.BinaryOpr
    ) -> tuple["Interval", set[str]]:
        if self.is_empty() or other.is_empty():
            return (Interval.bot(), set())
        a, b, c, d = self.low(), self.high(), other.low(), other.high()
        match opr:
            case jvm.BinaryOpr.Add:
                return (int32(a + c, b + d), set())
            case jvm.BinaryOpr.Sub:
                return (int32(a - d, b - c), set())
            case jvm.BinaryOpr.Mul:
                corners = [mul(x, y) for x in (a, b) for y in (c, d)]
                return (int32(min(corners), max(corners)), set())
            case jvm.BinaryOpr.Div | jvm.BinaryOpr.Rem:
                errors = {"divide by zero"} if c <= 0 <= d else set()
                output = Interval.bot()
                for low, high in other.parts():
                    if opr == jvm.BinaryOpr.Div:
                        corners = [div(x, y) for x in (a, b) for y in (low, high)]
                        result = int32(min(corners), max(corners))
                    else:
                        m = max(-low, high) - 1
                        result = Interval.make(
                            0 if a >= 0 else max(a, -m), 0 if b <= 0 else min(b, m)
                        )
                    output = output | result
                return (output, errors)
            case _:
                raise NotImplementedError(f"TODO: {opr}")

    def compare(self, other: "Interval", opr: jvm.CmpOpr) -> Iterable[bool]:
        if self.is_empty() or other.is_empty():
            return set()
        a, b, c, d = self.low(), self.high(), other.low(), other.high()
        overlap = max(a, c) <= min(b, d)
        same = a == b == c == d
        match opr:
            case jvm.CmpOpr.Eq | jvm.CmpOpr.Is:
                cases = {True: overlap, False: not same}
            case jvm.CmpOpr.Ne | jvm.CmpOpr.IsNot:
                cases = {True: not same, False: overlap}
            case jvm.CmpOpr.Lt:
                cases = {True: a < d, False: b >= c}
            case jvm.CmpOpr.Le:
                cases = {True: a <= d, False: b > c}
            case jvm.CmpOpr.Gt:
                cases = {True: b > c, False: a <= d}
            case jvm.CmpOpr.Ge:
                cases = {True: b >= c, False: a < d}
        return {k for k, v in cases.items() if v}


def mul(x, y):
    if x == 0 or y == 0:
        return 0
    return x * y


def div(x, y):
    if math.isinf(y):
        return 0
    if math.isinf(x):
        return x if y > 0 else -x
    q = abs(x) // abs(y)
    return q if (x < 0) == (y < 0) else -q


def int32(low, high) -> Interval:
    # outside the int range it may have wrapped around, so it could be anything
    if low < MIN or high > MAX:
        return Interval.top()
    return Interval.make(low, high)


@dataclass(frozen=True)
class SignInterval:
    sign: SignSet
    interval: Interval

    def __str__(self):
        return f"{self.sign}{self.interval}"

    def __sexpr__(self):
        return str(self)

    @classmethod
    def make(cls, sign: SignSet, interval: Interval) -> Self:
        signs = set(sign.signs)
        low, high = interval.low(), interval.high()
        if -1 not in signs:
            low = max(low, 0 if 0 in signs else 1)
        if 1 not in signs:
            high = min(high, 0 if 0 in signs else -1)
        if low >= 0:
            signs.discard(-1)
        if high <= 0:
            signs.discard(1)
        if not low <= 0 <= high:
            signs.discard(0)
        if not signs or low > high:
            return cls.bot()
        return cls(SignSet(frozenset(signs)), Interval.make(low, high))

    @classmethod
    def abstract(cls, values: Iterable[jvms.StackValue]) -> Self:
        values = list(values)
        return cls.make(SignSet.abstract(values), Interval.abstract(values))

    @classmethod
    def top(cls) -> Self:
        return cls(SignSet.top(), Interval.top())

    @classmethod
    def bot(cls) -> Self:
        return cls(SignSet(frozenset()), Interval.bot())

    def __contains__(self, value: jvms.StackValue) -> bool:
        return value in self.sign and value in self.interval

    def __le__(self, other: "SignInterval") -> bool:
        return self.sign <= other.sign and self.interval <= other.interval

    def __or__(self, other: "SignInterval") -> "SignInterval":
        return SignInterval.make(self.sign | other.sign, self.interval | other.interval)

    def __and__(self, other: "SignInterval") -> "SignInterval":
        return SignInterval.make(self.sign & other.sign, self.interval & other.interval)

    def widen(self, other: "SignInterval", k: Iterable[int]) -> "SignInterval":
        return SignInterval.make(
            self.sign.widen(other.sign, k), self.interval.widen(other.interval, k)
        )

    def arithmetic(
        self, other: "SignInterval", opr: jvm.BinaryOpr
    ) -> tuple["SignInterval", set[str]]:
        sign, errors1 = self.sign.arithmetic(other.sign, opr)
        interval, errors2 = self.interval.arithmetic(other.interval, opr)
        return (SignInterval.make(sign, interval), errors1 & errors2)

    def compare(self, other: "SignInterval", opr: jvm.CmpOpr) -> Iterable[bool]:
        return set(self.sign.compare(other.sign, opr)) & set(
            self.interval.compare(other.interval, opr)
        )

    def narrow(
        self, other: "SignInterval", opr: jvm.CmpOpr, outcome: bool
    ) -> "SignInterval":
        return SignInterval.make(
            self.sign.narrow(other.sign, opr, outcome),
            self.interval.narrow(other.interval, opr, outcome),
        )
