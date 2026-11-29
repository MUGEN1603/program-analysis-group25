import json
import re
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[3]
CLASS_FILE = Path("target/decompiled/jpamb/cases/Incremental.json")
PREFIX = "jpamb.cases.Incremental."
SIZE = PREFIX + "pageSize:(I)I"
COUNT = PREFIX + "pageCount:(II)I"
ITEMS = PREFIX + "itemsOnPage:(III)I"
LAST = PREFIX + "lastPageItems:(II)I"
PAGINATION = {SIZE, COUNT, ITEMS, LAST}


def rev0_class():
    raw = json.loads((ROOT / CLASS_FILE).read_text())
    raw["methods"] = [
        m for m in raw["methods"] if not re.search(r"Rev[1-9]\d*$", m["name"])
    ]
    return raw


def make_snapshot(tmp_path, name, raw, revision=0):
    from campaign_snapshot import Snapshot

    path = tmp_path / name / CLASS_FILE
    path.parent.mkdir(parents=True)
    path.write_text(json.dumps(raw))
    return Snapshot.load(path.parents[2], revision)


@pytest.fixture
def pagination(tmp_path):
    raw = rev0_class()
    before = make_snapshot(tmp_path, "before", raw)
    leaf = next(m for m in raw["methods"] if m["name"] == "pageSizeRev0")
    literal = leaf["code"]["bytecode"][2]["value"]
    assert literal["value"] == 10
    literal["value"] = 11
    return before, make_snapshot(tmp_path, "after", raw)


def scripted(inputs, invocations):
    """Run the same explicit inputs in the incremental and fresh campaigns."""
    from campaign import SCHEMA, Campaign, Trial, engine_identity
    from dynamic import execute_scalar

    import jvm

    def run(view, entry, config):
        invocations.append((view.identity, entry))
        seen = set()
        trials = []
        for ordinal, args in enumerate(inputs):
            result = execute_scalar(
                view.bytecode,
                jvm.AbsMethodID.decode(view.physical[entry]),
                args,
                config.limit,
            )
            new = set(result.entry_path) - seen
            seen.update(new)
            trials.append(Trial(ordinal, None, tuple(sorted(new)), result))
        return Campaign(
            entry, view.identity, SCHEMA, engine_identity(), config, tuple(trials)
        )

    return run
