import subprocess

from campaign import Config
from campaign_io import decode_records, encode_records
from conftest import PREFIX, ROOT, make_snapshot, rev0_class
from dynamic import execute_scalar
from hybrid import update

import jvm


def test_six_array_methods_against_java(pagination):
    from array_values import IntArray

    view, _ = pagination
    results = []
    for xs in [None, (), (0,), (1, 2, 2), (-1, 5)]:
        arg = IntArray(0 if xs is None else 1, xs or ())
        for n in (-1, 0, 2):
            for name, args in [
                ("prefixSums:([I)[I", (arg,)),
                ("rangeSum:([III)I", (arg, 0, n)),
                ("counts:([II)[I", (arg, n)),
                ("mostCommon:([II)I", (arg, n)),
                ("lcmOf:([I)I", (arg,)),
                ("makeBuckets:(I)[I", (n,)),
            ]:
                result = execute_scalar(
                    view.bytecode,
                    jvm.AbsMethodID.decode(view.physical[PREFIX + name]),
                    args,
                    500,
                )
                value = result.outcome
                if isinstance(value, IntArray):
                    value = str(list(value.values)) if value.ref else "null"
                results.append(str(value))
    java = subprocess.check_output(
        [
            "java",
            "-ea",
            "-cp",
            str(ROOT / "target/classes"),
            str(ROOT / "solutions/dynamic/tests/fixtures/ArrayOracle.java"),
        ],
        text=True,
    )
    assert results == java.splitlines()


def test_heap_inputs_preserve_aliases_and_visible_writes(tmp_path):
    from array_values import IntArray

    raw = rev0_class()
    rewrite = next(m for m in raw["methods"] if m["name"] == "rangeSumRev0")
    template = rewrite["params"][0]
    rewrite["params"] = [template, template]
    code = [
        {"opr": "load", "type": "ref", "index": 0},
        {"opr": "push", "value": {"type": "integer", "value": 0}},
        {"opr": "push", "value": {"type": "integer", "value": 7}},
        {"opr": "array_store", "type": "int"},
        {"opr": "load", "type": "ref", "index": 1},
        {"opr": "push", "value": {"type": "integer", "value": 0}},
        {"opr": "array_load", "type": "int"},
        {"opr": "return", "type": "int"},
    ]
    rewrite["code"]["bytecode"] = [dict(op, offset=i) for i, op in enumerate(code)]
    key = PREFIX + "rangeSum:([I[I)I"
    view = make_snapshot(tmp_path, "aliases", raw)
    for right, outcome in [(1, 7), (2, 0)]:
        args = (IntArray(1, (0,)), IntArray(right, (0,)))
        observed = execute_scalar(
            view.bytecode, jvm.AbsMethodID.decode(view.physical[key]), args, 100
        )
        assert observed.outcome == outcome
        assert observed.arguments == args
        assert observed.arguments_after == (
            IntArray(1, (7,)),
            IntArray(right, (outcome,)),
        )


def test_array_changes_rerun_and_round_trip(tmp_path):
    raw = rev0_class()
    old = make_snapshot(tmp_path, "old", raw)
    m = next(m for m in raw["methods"] if m["name"] == "prefixSumsRev0")
    m["code"]["bytecode"][2]["value"]["value"] = 2
    new = make_snapshot(tmp_path, "new", raw)
    key = PREFIX + "rangeSum:([III)I"
    config = Config(91, 17, 200)
    saved = update(None, old, {}, {key}, config, "full").records
    assert decode_records(encode_records(saved)) == saved
    result = update(old, new, saved, {key}, config, "behaviour")
    assert result.decisions[key].action == "rerun"
    assert result.records == update(None, new, {}, {key}, config, "full").records
    bucket = jvm.AbsMethodID.decode(new.physical[PREFIX + "makeBuckets:(I)[I"])
    large = execute_scalar(new.bytecode, bucket, (2**31 - 1,), 100)
    assert large.outcome == "unsupported" and "allocation" in large.diagnostic


def test_all_rev0_annotations_on_bounded_backend(pagination):
    from array_values import IntArray

    import jpamb

    view, _ = pagination
    cases = [
        case
        for case in jpamb.Suite(ROOT).cases(eff=jpamb.Effect(None))
        if case.methodid.encode().startswith(PREFIX)
        and case.methodid.extension.name.endswith("Rev0")
    ]
    assert len(cases) == 66 and len({c.methodid for c in cases}) == 20
    cutoffs = []
    cutoff_at_200 = []
    for case in cases:
        args = tuple(
            IntArray(1, tuple(v.values)) if isinstance(v, jpamb.case.Array) else v.value
            for v in case.input.values
        )
        first = execute_scalar(view.bytecode, case.methodid, args, 200)
        if first.outcome == "step limit reached":
            cutoff_at_200.append(case.methodid.extension.name)
        else:
            assert (
                first.outcome if isinstance(first.outcome, str) else "ok"
            ) == case.result
        trial = execute_scalar(view.bytecode, case.methodid, args, 1000)
        if case.result == "*":
            assert trial.outcome == "step limit reached"
            cutoffs.append(case.methodid.extension.name)
        else:
            assert (
                trial.outcome if isinstance(trial.outcome, str) else "ok"
            ) == case.result, case
    assert sorted(cutoff_at_200) == ["daysBetweenRev0"] * 2 + [
        "digitCountRev0",
        "widthRev0",
    ]
    assert sorted(cutoffs) == ["digitCountRev0", "widthRev0"]


def test_all_terminating_cases_against_compiled_classes(pagination):
    from array_values import IntArray

    import jpamb

    view, _ = pagination
    requests, observed = [], []
    for case in jpamb.Suite(ROOT).cases(eff=jpamb.Effect(None)):
        if (
            not case.methodid.encode().startswith(PREFIX)
            or not case.methodid.extension.name.endswith("Rev0")
            or case.result == "*"
        ):
            continue
        args = tuple(
            IntArray(1, tuple(v.values)) if isinstance(v, jpamb.case.Array) else v.value
            for v in case.input.values
        )
        tokens = [
            str(list(a.values)).replace(" ", "") if isinstance(a, IntArray) else str(a)
            for a in args
        ]
        requests.append(" ".join([case.methodid.extension.name, *tokens]))
        outcome = execute_scalar(view.bytecode, case.methodid, args, 1000).outcome
        if isinstance(outcome, IntArray):
            observed.append(str(list(outcome.values)) if outcome.ref else "null")
        else:
            observed.append("void" if outcome is None else str(outcome).lower())
    java = subprocess.check_output(
        [
            "java",
            "-ea",
            "-cp",
            str(ROOT / "target/classes"),
            str(ROOT / "solutions/dynamic/tests/fixtures/Rev0Oracle.java"),
        ],
        text=True,
        input="\n".join(requests) + "\n",
    )
    assert len(observed) == 64
    assert observed == java.splitlines()


def test_reference_null_and_equality_checks_execute_and_reject_bad_conditions(
    tmp_path,
):
    from array_values import IntArray

    raw = rev0_class()
    one_arg = next(m for m in raw["methods"] if m["name"] == "prefixSumsRev0")["params"]
    two_args = [one_arg[0], one_arg[0]]

    def add_method(name, params, ops):
        raw["methods"].append(
            {
                "name": name,
                "access": ["public", "static"],
                "params": params,
                "returns": {"type": "int"},
                "annotations": [],
                "exceptions": [],
                "code": {
                    "max_locals": len(params),
                    "max_stack": 4,
                    "exceptions": [],
                    "bytecode": [dict(op, offset=i) for i, op in enumerate(ops)],
                },
            }
        )

    add_method(
        "nullCheckRev0",
        one_arg,
        [
            {"opr": "load", "type": "ref", "index": 0},
            {"opr": "ifz", "condition": "isnot", "target": 4},
            {"opr": "push", "value": {"type": "integer", "value": -1}},
            {"opr": "return", "type": "int"},
            {"opr": "load", "type": "ref", "index": 0},
            {"opr": "arraylength"},
            {"opr": "return", "type": "int"},
        ],
    )
    add_method(
        "nonNullCheckRev0",
        one_arg,
        [
            {"opr": "load", "type": "ref", "index": 0},
            {"opr": "ifz", "condition": "is", "target": 5},
            {"opr": "load", "type": "ref", "index": 0},
            {"opr": "arraylength"},
            {"opr": "return", "type": "int"},
            {"opr": "push", "value": {"type": "integer", "value": -1}},
            {"opr": "return", "type": "int"},
        ],
    )
    add_method(
        "aliasCheckRev0",
        two_args,
        [
            {"opr": "load", "type": "ref", "index": 0},
            {"opr": "load", "type": "ref", "index": 1},
            {"opr": "if", "condition": "isnot", "target": 5},
            {"opr": "push", "value": {"type": "integer", "value": 1}},
            {"opr": "return", "type": "int"},
            {"opr": "push", "value": {"type": "integer", "value": 0}},
            {"opr": "return", "type": "int"},
        ],
    )
    add_method(
        "badCondRev0",
        one_arg,
        [
            {"opr": "load", "type": "ref", "index": 0},
            {"opr": "ifz", "condition": "bogus", "target": 3},
            {"opr": "push", "value": {"type": "integer", "value": 0}},
            {"opr": "return", "type": "int"},
        ],
    )

    view = make_snapshot(tmp_path, "refs", raw)
    assert PREFIX + "nullCheck:([I)I" not in view.unsupported
    assert PREFIX + "nonNullCheck:([I)I" not in view.unsupported
    assert PREFIX + "aliasCheck:([I[I)I" not in view.unsupported
    assert "unsupported condition bogus" in view.unsupported[PREFIX + "badCond:([I)I"]

    null_check = jvm.AbsMethodID.decode(view.physical[PREFIX + "nullCheck:([I)I"])
    nonnull_check = jvm.AbsMethodID.decode(view.physical[PREFIX + "nonNullCheck:([I)I"])
    alias_check = jvm.AbsMethodID.decode(view.physical[PREFIX + "aliasCheck:([I[I)I"])

    assert (
        execute_scalar(view.bytecode, null_check, (IntArray(0, ()),), 50).outcome == -1
    )
    assert (
        execute_scalar(view.bytecode, null_check, (IntArray(1, (10, 20)),), 50).outcome
        == 2
    )
    assert (
        execute_scalar(view.bytecode, nonnull_check, (IntArray(0, ()),), 50).outcome
        == -1
    )
    assert (
        execute_scalar(view.bytecode, nonnull_check, (IntArray(1, (7,)),), 50).outcome
        == 1
    )
    assert (
        execute_scalar(
            view.bytecode, alias_check, (IntArray(1, (5,)), IntArray(1, (5,))), 50
        ).outcome
        == 1
    )
    assert (
        execute_scalar(
            view.bytecode, alias_check, (IntArray(1, (5,)), IntArray(2, (5,))), 50
        ).outcome
        == 0
    )
