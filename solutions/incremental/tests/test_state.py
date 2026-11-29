import abstractions as ab
import pytest
import static
from hypothesis import given
from hypothesis import strategies as st

import jvm
import jvm.state as jvms

PC = jvms.PC(jvm.AbsMethodID.decode("jpamb.cases.Simple.assertFalse:()V"), 0)


def st_signset():
    return (
        st.sets(st.integers(min_value=-1, max_value=1)).map(frozenset).map(ab.SignSet)
    )


@st.composite
def st_states(draw):
    nlocals = draw(st.integers(min_value=0, max_value=4))
    nstack = draw(st.integers(min_value=0, max_value=3))
    local = st.integers(min_value=0, max_value=max(nlocals - 1, 0))
    bounds = st.sets(st.tuples(local, local), max_size=3) if nlocals else st.just(set())

    def state():
        return static.State(
            tuple(draw(st_signset()) for _ in range(nlocals)),
            tuple(draw(st_signset()) for _ in range(nstack)),
            bounds=frozenset(draw(bounds)),
        )

    return state(), state(), state()


@st.composite
def st_frames(draw):
    nlocals = draw(st.integers(min_value=0, max_value=4))
    nstack = draw(st.integers(min_value=0, max_value=3))
    ints = st.integers(min_value=-(2**31), max_value=2**31 - 1).map(jvms.StackInt)

    def frame():
        locals = [draw(ints) for _ in range(nlocals)]
        stack = [draw(ints) for _ in range(nstack)]
        return jvms.Frame(jvms.Locals(locals), jvms.OperandStack.from_values(stack), PC)

    frames = [frame() for _ in range(draw(st.integers(min_value=1, max_value=5)))]
    other = static.State(
        tuple(draw(st_signset()) for _ in range(nlocals)),
        tuple(draw(st_signset()) for _ in range(nstack)),
    )
    return frames, other


@given(st_states())
def test_state_is_poset(states):
    a, b, c = states
    ab.is_poset(a, b, c)


@given(st_states())
def test_state_is_lattice(states):
    a, b, c = states
    assert a <= a | b and b <= a | b
    assert a & b <= a and a & b <= b
    if a <= c and b <= c:
        assert a | b <= c
    if c <= a and c <= b:
        assert c <= a & b


@given(st_states())
def test_state_bot(states):
    a, _, _ = states
    assert static.BOT <= a
    assert static.BOT | a == a
    assert a | static.BOT == a
    assert a & static.BOT == static.BOT
    assert static.State.abstract([]) == static.BOT


@given(st_frames())
def test_state_is_galoi(data):
    frames, other = data
    abstracted = static.State.abstract(frames)
    for f in frames:
        assert f in abstracted
    if abstracted <= other:
        for f in frames:
            assert f in other


@given(st_states())
def test_state_widen(states):
    a, b, _ = states
    assert a.widen(b, []) == a | b
    assert static.BOT.widen(a, []) == a
    assert a.widen(static.BOT, []) == a


DOMAIN = ab.SignInterval
TOP = DOMAIN.top()
LENGTH = static.span(DOMAIN, 0, ab.MAX)
LEN0 = ("len", 0)


def results(opcode, state):
    return list(static.manystep({PC: opcode}, PC, state, DOMAIN))


def test_store_forgets_bounds():
    state = static.State((TOP, TOP, TOP), (), bounds=frozenset({(1, 0), (2, 0)}))
    assert state.store(1, TOP).bounds == {(2, 0)}
    assert state.store(0, TOP).bounds == frozenset()
    assert state.store(2, TOP).store(1, TOP).bounds == frozenset()


def test_store_forgets_length_names():
    state = static.State((TOP,), ()).push(TOP, LEN0)
    assert state.store(0, TOP).names == (-1,)


@pytest.mark.parametrize(
    "name1, name2, op, res, expected",
    [
        (1, LEN0, jvm.CmpOpr.Lt, True, (1, 0)),
        (1, LEN0, jvm.CmpOpr.Ge, False, (1, 0)),
        (1, LEN0, jvm.CmpOpr.Ge, True, None),
        (1, LEN0, jvm.CmpOpr.Le, True, None),
        (LEN0, 1, jvm.CmpOpr.Gt, True, (1, 0)),
        (LEN0, 1, jvm.CmpOpr.Le, False, (1, 0)),
        (-1, LEN0, jvm.CmpOpr.Lt, True, None),
        (1, 2, jvm.CmpOpr.Lt, True, None),
    ],
)
def test_below_length(name1, name2, op, res, expected):
    assert static.below_length(name1, name2, op, res) == expected


def test_array_length_is_named():
    ref = static.Ref(False, LENGTH)
    state = static.State((ref,), ()).push(ref, 0)
    [(_, after)] = results(jvm.ArrayLength(offset=0), state)
    assert after.names == (LEN0,)


def test_loop_condition_adds_bound():
    state = static.State((static.Ref(False, LENGTH), LENGTH), ())
    state = state.push(LENGTH, 1).push(LENGTH, LEN0)
    branches = results(jvm.If(offset=0, condition=jvm.CmpOpr.Ge, target=10), state)
    assert {pc.offset: (1, 0) in after.bounds for pc, after in branches} == {
        1: True,
        10: False,
    }


def test_array_load_uses_bound():
    ref = static.Ref(False, LENGTH)
    state = static.State((ref, LENGTH), ()).push(ref, 0).push(LENGTH, 1)
    load = jvm.ArrayLoad(offset=0, type=jvm.Int())
    assert "out of bounds" in results(load, state)
    assert "out of bounds" not in results(load, state.bound(1, 0))

    negative = static.State((ref, TOP), ()).push(ref, 0).push(TOP, 1)
    assert "out of bounds" in results(load, negative.bound(1, 0))


def st_refs():
    lengths = st.sets(st.integers(min_value=0, max_value=ab.MAX).map(jvms.StackInt))
    return st.builds(static.Ref, st.booleans(), lengths.map(DOMAIN.abstract))


def ref_contains(ref, array):
    if array is None:
        return ref.null
    return jvms.StackInt(len(array)) in ref.length


@given(st_refs(), st_refs(), st_refs())
def test_ref_is_lattice(a, b, c):
    ab.is_poset(a, b, c)
    assert a <= a | b and b <= a | b
    assert a & b <= a and a & b <= b
    if a <= c and b <= c:
        assert a | b <= c
    if c <= a and c <= b:
        assert c <= a & b


@given(st_refs(), st_refs(), st.lists(st.integers(min_value=0, max_value=100)))
def test_ref_widen(a, b, k):
    w = a.widen(b, k)
    assert a <= w and b <= w


@given(st.lists(st.one_of(st.none(), st.lists(st.integers(), max_size=5))), st_refs())
def test_ref_is_galoi(arrays, other):
    lengths = [jvms.StackInt(len(a)) for a in arrays if a is not None]
    abstracted = static.Ref(None in arrays, DOMAIN.abstract(lengths))
    assert all(ref_contains(abstracted, a) for a in arrays)
    if abstracted <= other:
        assert all(ref_contains(other, a) for a in arrays)


def test_null_array_length():
    ref = static.Ref(True, DOMAIN.bot())
    state = static.State((ref,), ()).push(ref, 0)
    assert results(jvm.ArrayLength(offset=0), state) == ["null pointer"]


def test_newarray_reports_negative_array_size():
    new_int_array = jvm.NewArray(offset=0, type=jvm.Int(), dim=1)
    top_outcomes = results(new_int_array, static.State((TOP,), ()).push(TOP))
    assert "negative array size" in top_outcomes
    assert any(isinstance(r, tuple) for r in top_outcomes)

    neg = DOMAIN.abstract([jvms.StackInt(ab.MIN), jvms.StackInt(-1)])
    assert results(new_int_array, static.State((neg,), ()).push(neg)) == [
        "negative array size"
    ]

    pos_outcomes = results(new_int_array, static.State((LENGTH,), ()).push(LENGTH))
    assert "negative array size" not in pos_outcomes
    assert len(pos_outcomes) == 1


def test_ifz_ref_is_and_isnot_narrow_null_and_nonnull():
    ref = static.Ref(True, LENGTH)
    state = static.State((ref,), ()).push(ref, 0)

    is_branches = {
        pc.offset: after.load(0)
        for pc, after in results(
            jvm.Ifz(offset=0, condition=jvm.CmpOpr.Is, target=10), state
        )
    }
    assert is_branches == {
        10: static.Ref(True, DOMAIN.bot()),
        1: static.Ref(False, LENGTH),
    }

    isnot_branches = {
        pc.offset: after.load(0)
        for pc, after in results(
            jvm.Ifz(offset=0, condition=jvm.CmpOpr.IsNot, target=10), state
        )
    }
    assert isnot_branches == {
        1: static.Ref(True, DOMAIN.bot()),
        10: static.Ref(False, LENGTH),
    }
