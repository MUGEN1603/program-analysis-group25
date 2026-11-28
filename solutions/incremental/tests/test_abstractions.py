import abstractions as ab
import pytest
from hypothesis import given
from hypothesis import strategies as st

import jvm
import jvm.state as jvms


def st_i32():
    return st.integers(min_value=ab.MIN, max_value=ab.MAX)


def st_u32():
    return st.integers(min_value=0, max_value=2**32)


def st_stack_ints():
    return st_i32().map(jvms.StackInt)


def st_stack_refs():
    return st_u32().map(jvms.StackReference)


def st_signset():
    return (
        st.sets(st.integers(min_value=-1, max_value=1)).map(frozenset).map(ab.SignSet)
    )


@given(st_signset(), st_signset(), st_signset())
def test_signset_is_poset(a: ab.SignSet, b: ab.SignSet, c: ab.SignSet):
    ab.is_poset(a, b, c)


@given(st_signset(), st_signset(), st_signset())
def test_signset_is_lattice(a: ab.SignSet, b: ab.SignSet, c: ab.SignSet):
    ab.is_lattice(a, b, c)


@given(st.sets(st_stack_ints()), st_signset())
def test_signset_is_galoi(a: set[jvms.StackInt], b: ab.SignSet):
    ab.is_galoi(a, b)


def wrap(v):
    return (v - ab.MIN) % 2**32 + ab.MIN


def arithmetic(opr, x, y):
    match opr:
        case jvm.BinaryOpr.Add:
            return jvms.StackInt(wrap(x.value + y.value))
        case jvm.BinaryOpr.Sub:
            return jvms.StackInt(wrap(x.value - y.value))
        case jvm.BinaryOpr.Mul:
            return jvms.StackInt(wrap(x.value * y.value))
        case jvm.BinaryOpr.Div:
            q = abs(x.value) // abs(y.value)
            return jvms.StackInt(wrap(q if (x.value < 0) == (y.value < 0) else -q))
        case jvm.BinaryOpr.Rem:
            r = abs(x.value) % abs(y.value)
            return jvms.StackInt(r if x.value >= 0 else -r)
        case _:
            raise NotImplementedError("TODO")


DIVISIONS = [jvm.BinaryOpr.Div, jvm.BinaryOpr.Rem]


@given(
    st.sampled_from(list(jvm.BinaryOpr)),
    st.sets(st_stack_ints()),
    st.sets(
        st_stack_ints(),
    ),
)
def test_signset_arithmetic(
    opr: jvm.BinaryOpr, xs: set[jvms.StackInt], ys: set[jvms.StackInt]
):
    real = ab.SignSet.abstract(
        arithmetic(opr, x, y)
        for x in xs
        for y in ys
        if not (opr in DIVISIONS and y.value == 0)
    )
    (abstracted, errs) = ab.SignSet.abstract(xs).arithmetic(
        ab.SignSet.abstract(ys), opr
    )
    assert real <= abstracted
    if opr in DIVISIONS and xs and jvms.StackInt(0) in ys:
        assert "divide by zero" in errs


def compare(opr, x, y):
    match opr:
        case jvm.CmpOpr.Eq | jvm.CmpOpr.Is:
            return x.value == y.value
        case jvm.CmpOpr.Ne | jvm.CmpOpr.IsNot:
            return x.value != y.value
        case jvm.CmpOpr.Lt:
            return x.value < y.value
        case jvm.CmpOpr.Le:
            return x.value <= y.value
        case jvm.CmpOpr.Gt:
            return x.value > y.value
        case jvm.CmpOpr.Ge:
            return x.value >= y.value


@given(
    st.sampled_from(list(jvm.CmpOpr)),
    st.sets(st_stack_ints()),
    st.sets(
        st_stack_ints(),
    ),
)
def test_signset_compare(
    opr: jvm.CmpOpr, xs: set[jvms.StackInt], ys: set[jvms.StackInt]
):
    real = {compare(opr, x, y) for x in xs for y in ys}
    abstracted = set(ab.SignSet.abstract(xs).compare(ab.SignSet.abstract(ys), opr))
    assert real <= abstracted


@st.composite
def st_interval(draw):
    if draw(st.integers(min_value=0, max_value=9)) == 0:
        return ab.Interval.bot()
    min, max = sorted([draw(st_i32()), draw(st_i32())])
    if draw(st.booleans()):
        min = None
    if draw(st.booleans()):
        max = None
    return ab.Interval(min, max)


@given(st_interval(), st_interval(), st_interval())
def test_interval_is_poset(a: ab.Interval, b: ab.Interval, c: ab.Interval):
    ab.is_poset(a, b, c)


@given(st_interval(), st_interval(), st_interval())
def test_interval_is_lattice(a: ab.Interval, b: ab.Interval, c: ab.Interval):
    ab.is_lattice(a, b, c)


@given(st.sets(st_stack_ints()), st_interval())
def test_lnterval_is_galoi(a: set[jvms.StackInt], b: ab.Interval):
    ab.is_galoi(a, b)


@given(st.sets(st_stack_ints()))
def test_interval_abstraction_valid(xs: set[jvms.StackInt]):
    r = ab.Interval.abstract(xs)
    assert all(x in r for x in xs)


@given(st.sets(st_stack_ints()), st.sets(st_stack_ints()))
def test_interval_abstraction_distributes(
    xs: set[jvms.StackInt], ys: set[jvms.StackInt]
):
    assert (ab.Interval.abstract(xs) | ab.Interval.abstract(ys)) == (
        ab.Interval.abstract(xs | ys)
    )


@given(
    st.sampled_from(list(jvm.BinaryOpr)),
    st.sets(st_stack_ints()),
    st.sets(st_stack_ints()),
)
def test_interval_arithmetic(
    opr: jvm.BinaryOpr, xs: set[jvms.StackInt], ys: set[jvms.StackInt]
):
    (r, errs) = ab.Interval.abstract(xs).arithmetic(ab.Interval.abstract(ys), opr)
    for x in xs:
        for y in ys:
            if opr in DIVISIONS and y.value == 0:
                assert "divide by zero" in errs
            else:
                assert arithmetic(opr, x, y) in r


@given(
    st.sampled_from(list(jvm.CmpOpr)),
    st.sets(st_stack_ints()),
    st.sets(st_stack_ints()),
)
def test_interval_compare(
    opr: jvm.CmpOpr, xs: set[jvms.StackInt], ys: set[jvms.StackInt]
):
    real = {compare(opr, x, y) for x in xs for y in ys}
    abstracted = set(ab.Interval.abstract(xs).compare(ab.Interval.abstract(ys), opr))
    assert real <= abstracted


def st_constants():
    return st.lists(st_i32(), max_size=5)


@given(st_interval(), st_interval(), st_constants())
def test_interval_widen_grows(a: ab.Interval, b: ab.Interval, k: list[int]):
    w = a.widen(b, k)
    assert a <= w and b <= w


@given(st_interval(), st.lists(st_interval(), max_size=30), st_constants())
def test_interval_widen_terminates(a: ab.Interval, bs: list[ab.Interval], k: list[int]):
    changes = 0
    for b in bs:
        w = a.widen(b, k)
        if w != a:
            changes += 1
        a = w
    assert changes <= 2 * (len(set(k)) + 1) + 1


def test_interval_widen_growing_chain():
    a = ab.Interval(0, 0)
    changes = 0
    for n in range(1000):
        w = a.widen(ab.Interval(0, n), [0, 1, 10, 100])
        if w != a:
            changes += 1
        a = w
    assert a == ab.Interval(0, None)
    assert changes == 4


def test_interval_widen_loop():
    for k, expected in [
        ([0, 1, 100], ab.Interval(0, 100)),
        ([0, 1], ab.Interval(0, None)),
    ]:
        i = ab.Interval(0, 0)
        for _ in range(10):
            body, _ = (i & ab.Interval(None, 99)).arithmetic(
                ab.Interval(1, 1), jvm.BinaryOpr.Add
            )
            i = i.widen(body, k)
        assert i == expected


@given(st_signset(), st_signset())
def test_signset_widen_is_join(a: ab.SignSet, b: ab.SignSet):
    assert a.widen(b, []) == a | b


def st_values():
    return st.sets(
        st.one_of(st_i32(), st.integers(min_value=-5, max_value=5)).map(jvms.StackInt)
    )


DOMAINS = [ab.SignSet, ab.Interval, ab.SignInterval]


@given(
    st.sampled_from(DOMAINS),
    st.sampled_from(list(jvm.CmpOpr)),
    st.booleans(),
    st_values(),
    st_values(),
)
def test_narrow(domain, opr, outcome, xs, ys):
    narrowed = domain.abstract(xs).narrow(domain.abstract(ys), opr, outcome)
    for x in xs:
        if any(compare(opr, x, y) == outcome for y in ys):
            assert x in narrowed


@given(st_values(), st_values())
def test_signinterval_join(xs, ys):
    a, b = ab.SignInterval.abstract(xs), ab.SignInterval.abstract(ys)
    j = a | b
    assert a <= j and b <= j
    assert all(x in j for x in xs | ys)


@given(st.sampled_from(list(jvm.BinaryOpr)), st_values(), st_values())
def test_signinterval_arithmetic(opr, xs, ys):
    (r, errs) = ab.SignInterval.abstract(xs).arithmetic(
        ab.SignInterval.abstract(ys), opr
    )
    for x in xs:
        for y in ys:
            if opr in DIVISIONS and y.value == 0:
                assert "divide by zero" in errs
            else:
                assert arithmetic(opr, x, y) in r


@pytest.mark.parametrize("domain", DOMAINS)
@pytest.mark.parametrize(
    "opr, x, y",
    [
        (jvm.BinaryOpr.Add, ab.MAX, 1),
        (jvm.BinaryOpr.Add, ab.MIN, ab.MIN),
        (jvm.BinaryOpr.Sub, 0, ab.MIN),
        (jvm.BinaryOpr.Sub, ab.MIN, 1),
        (jvm.BinaryOpr.Mul, 65536, 65536),
        (jvm.BinaryOpr.Mul, ab.MAX, 2),
        (jvm.BinaryOpr.Div, ab.MIN, -1),
    ],
)
def test_wraparound(domain, opr, x, y):
    x, y = jvms.StackInt(x), jvms.StackInt(y)
    r, _ = domain.abstract([x]).arithmetic(domain.abstract([y]), opr)
    assert arithmetic(opr, x, y) in r


@given(st.sampled_from(list(jvm.CmpOpr)), st_values(), st_values())
def test_signinterval_compare(opr, xs, ys):
    real = {compare(opr, x, y) for x in xs for y in ys}
    abstracted = set(
        ab.SignInterval.abstract(xs).compare(ab.SignInterval.abstract(ys), opr)
    )
    assert real <= abstracted
