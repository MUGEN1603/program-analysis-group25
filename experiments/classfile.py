"""Apply an edit from ``edits.py`` to a compiled .class file.

The JVM2JSON instructions keep their bytecode offset, so an edit that keeps the
size of its instructions can be written into the class file in place: a
constant, a comparison or an arithmetic operator. Existing tools such as
SpotBugs read class files, so this lets them see exactly the edited method.
"""

import struct

IF = {"eq": 0x9F, "ne": 0xA0, "lt": 0xA1, "ge": 0xA2, "gt": 0xA3, "le": 0xA4}
IFZ = {"eq": 0x99, "ne": 0x9A, "lt": 0x9B, "ge": 0x9C, "gt": 0x9D, "le": 0x9E}
BINARY = {"add": 0x60, "sub": 0x64, "mul": 0x68, "div": 0x6C, "rem": 0x70}
ICONST, BIPUSH, SIPUSH = 0x03, 0x10, 0x11  # iconst_0, bipush, sipush


class Unpatchable(ValueError):
    """The edit changes the size of an instruction."""


def code_offsets(data: bytes) -> dict[str, int]:
    """Where the bytecode of each method starts in the class file."""
    pos = 10
    count = struct.unpack_from(">H", data, 8)[0]
    utf8 = {}
    i = 1
    while i < count:
        tag = data[pos]
        if tag == 1:
            (n,) = struct.unpack_from(">H", data, pos + 1)
            utf8[i] = data[pos + 3 : pos + 3 + n].decode("utf-8", "replace")
            pos += 3 + n
        elif tag in (3, 4, 9, 10, 11, 12, 17, 18):
            pos += 5
        elif tag in (5, 6):
            pos += 9
            i += 1  # long and double take two slots
        elif tag in (7, 8, 16, 19, 20):
            pos += 3
        elif tag == 15:
            pos += 4
        else:
            raise ValueError(f"unknown constant tag {tag}")
        i += 1
    pos += 6
    (interfaces,) = struct.unpack_from(">H", data, pos)
    pos += 2 + 2 * interfaces

    def members(pos, found=None):
        (n,) = struct.unpack_from(">H", data, pos)
        pos += 2
        for _ in range(n):
            _, name, _, attrs = struct.unpack_from(">HHHH", data, pos)
            pos += 8
            for _ in range(attrs):
                attr, length = struct.unpack_from(">HI", data, pos)
                if found is not None and utf8[attr] == "Code":
                    found[utf8[name]] = (
                        pos + 6 + 8
                    )  # max_stack, max_locals, code_length
                pos += 6 + length
        return pos

    pos = members(pos)  # fields
    found = {}
    members(pos, found)
    return found


def _const(code: bytearray, at: int, value: int):
    op = code[at]
    if ICONST - 1 <= op <= ICONST + 5:
        if not -1 <= value <= 5:
            raise Unpatchable(f"iconst cannot hold {value}")
        code[at] = ICONST + value
    elif op == BIPUSH:
        if not -128 <= value <= 127:
            raise Unpatchable(f"bipush cannot hold {value}")
        code[at + 1] = value & 0xFF
    elif op == SIPUSH:
        struct.pack_into(">h", code, at + 1, value)
    else:
        raise Unpatchable(f"opcode {op:#x} is not an integer constant")


def _condition(code: bytearray, at: int, opr: str, condition: str):
    code[at] = (IF if opr == "if" else IFZ)[condition]


def patch(data: bytes, edit, raw: dict) -> bytes:
    """``data`` with ``edit`` applied; ``raw`` is the unedited JVM2JSON class."""
    edited = edit.apply(raw)
    old = next(m for m in raw["methods"] if m["name"] == edit.method)["code"][
        "bytecode"
    ]
    new = next(m for m in edited["methods"] if m["name"] == edit.method)["code"][
        "bytecode"
    ]
    out = bytearray(data)
    start = code_offsets(data)[edit.method]
    for a, b in zip(old, new):
        if a == b:
            continue
        at = start + a["offset"]
        if a["opr"] == "push":
            _const(out, at, b["value"]["value"])
        elif a["opr"] in ("if", "ifz"):
            _condition(out, at, a["opr"], b["condition"])
        elif a["opr"] == "binary":
            out[at] = BINARY[b["operant"]]
        else:
            raise Unpatchable(f"cannot write {a['opr']}")
    return bytes(out)
