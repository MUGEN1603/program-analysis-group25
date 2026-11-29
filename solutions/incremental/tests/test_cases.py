import re
import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).parents[3]
ANALYSIS = Path(sys.executable).with_name("static-analysis")


def case_outcomes():
    outcomes = {}
    for line in (ROOT / "target/stats/cases.txt").read_text().splitlines():
        method, case = line.split(None, 1)
        if re.search(r"Rev[1-9]\d*:", method):
            continue
        outcomes.setdefault(method, set()).add(case.split("->")[1].strip())
    return outcomes


OUTCOMES = case_outcomes()


@pytest.mark.parametrize("method", sorted(OUTCOMES))
def test_analysis_allows_every_case(method):
    out = subprocess.run(
        [ANALYSIS, method], cwd=ROOT, capture_output=True, text=True, check=True
    ).stdout
    allowed = {
        q
        for q, answer in re.findall(r"^(.+);(\w+)$", out, re.MULTILINE)
        if answer != "no"
    }
    assert OUTCOMES[method] <= allowed
