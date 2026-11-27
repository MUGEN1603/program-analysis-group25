"""Abstract values as JSON, for the ``return`` field of a saved summary.

The analysis works with ``SignSet``, ``Interval`` and ``SignInterval`` for ints,
``Ref`` for arrays and ``Bot`` for "never returns"; a void method returns ``None``.
The summary check compares digests of the JSON, so equal values must give equal
JSON: signs are sorted and interval bounds are always written as numbers.

Formats::

    {"kind": "int", "sign": [-1, 0, 1], "interval": [-2147483648, 5]}
    {"kind": "int", "sign": [1]}                 # SignSet alone
    {"kind": "int", "interval": [0, 9]}          # Interval alone
    {"kind": "int", "sign": [], "interval": null}   # an empty int value
    {"kind": "array", "null": true, "length": <int value or bot>}
    {"kind": "bot"}
    {"kind": "void"}

These functions live here, not on the classes, so the analysis code is unchanged.
"""

from abstractions import Interval, SignInterval, SignSet
from static import BOT, Bot, Ref


def _interval_to_json(i: Interval) -> list[int] | None:
    return None if i.is_empty() else [i.low(), i.high()]


def _interval_from_json(j) -> Interval:
    return Interval.bot() if j is None else Interval(j[0], j[1])


def value_to_json(value) -> dict:
    match value:
        case None:
            return {"kind": "void"}
        case Bot():
            return {"kind": "bot"}
        case Ref(null=null, length=length):
            return {"kind": "array", "null": null, "length": value_to_json(length)}
        case SignInterval(sign=sign, interval=interval):
            return {
                "kind": "int",
                "sign": sorted(sign.signs),
                "interval": _interval_to_json(interval),
            }
        case SignSet(signs=signs):
            return {"kind": "int", "sign": sorted(signs)}
        case Interval():
            return {"kind": "int", "interval": _interval_to_json(value)}
    raise TypeError(f"no JSON form for abstract value {value!r}")


def value_from_json(j: dict):
    match j["kind"]:
        case "void":
            return None
        case "bot":
            return BOT
        case "array":
            return Ref(j["null"], value_from_json(j["length"]))
        case "int":
            has_sign, has_interval = "sign" in j, "interval" in j
            sign = SignSet(frozenset(j["sign"])) if has_sign else None
            interval = _interval_from_json(j["interval"]) if has_interval else None
            if has_sign and has_interval:
                return SignInterval(sign, interval)
            if has_sign:
                return sign
            if has_interval:
                return interval
    raise ValueError(f"not an abstract value: {j!r}")
