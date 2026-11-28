import json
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


def make_snapshot(tmp_path, name, raw, revision=0):
    from campaign_snapshot import Snapshot

    path = tmp_path / name / CLASS_FILE
    path.parent.mkdir(parents=True)
    path.write_text(json.dumps(raw))
    return Snapshot.load(path.parents[2], revision)


@pytest.fixture
def pagination(tmp_path):
    raw = json.loads((ROOT / CLASS_FILE).read_text())
    before = make_snapshot(tmp_path, "before", raw)
    leaf = next(m for m in raw["methods"] if m["name"] == "pageSizeRev0")
    literal = leaf["code"]["bytecode"][2]["value"]
    assert literal["value"] == 10
    literal["value"] = 11
    return before, make_snapshot(tmp_path, "after", raw)
