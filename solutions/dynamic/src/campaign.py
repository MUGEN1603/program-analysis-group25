"""Method-local coverage-guided campaigns for the bounded scalar interpreter."""

import hashlib
import json
import random
import sys
from dataclasses import dataclass
from functools import cache
from pathlib import Path

from dynamic import execute_scalar, int32
from invalidation import Snapshot
from scalar_execution import ScalarExecution

import jvm

SCHEMA = 1
BOUNDARIES = (0, 1, -1, -(2**31), 2**31 - 1)
INCONCLUSIVE = {"step limit reached", "unsupported"}


@cache
def engine_identity() -> str:
    """Invalidate old experiments after changing execution, guidance or scope."""
    here = Path(__file__).parent
    files = [
        here / f
        for f in (
            "campaign.py",
            "dynamic.py",
            "scalar_execution.py",
            "recorded_calls.py",
            "invalidation.py",
        )
    ]
    import jpamb

    for package in (jvm, jpamb):
        files.extend(sorted(Path(package.__file__).parent.glob("*.py")))
    digest = hashlib.sha256(str(sys.version_info[:3]).encode())
    for file in files:
        digest.update(hashlib.sha256(file.read_bytes()).digest())
    return digest.hexdigest()


@dataclass(frozen=True)
class Config:
    seed: int = 20261124
    attempts: int = 24
    limit: int = 200

    def __post_init__(self):
        if not all(type(n) is int for n in (self.seed, self.attempts, self.limit)):
            raise ValueError("Campaign settings must be integers")
        if self.attempts < 1 or self.limit < 0:
            raise ValueError(
                "Expected positive attempts and a nonnegative instruction limit"
            )


@dataclass(frozen=True)
class Trial:
    ordinal: int
    parent: int | None
    new_coverage: tuple[int, ...]
    execution: ScalarExecution


@dataclass(frozen=True)
class Campaign:
    entry: str
    revision: str
    schema: int
    engine: str
    config: Config
    trials: tuple[Trial, ...]

    @property
    def witnesses(self):
        first = {}
        for trial in self.trials:
            outcome = trial.execution.outcome
            if isinstance(outcome, str) and outcome not in INCONCLUSIVE:
                first.setdefault(outcome, trial.ordinal)
        return first

    @property
    def complete(self):
        return len(self.trials) == self.config.attempts and all(
            t.execution.outcome not in INCONCLUSIVE for t in self.trials
        )


def supports_signature(method):
    scalar = (jvm.Int(), jvm.Boolean())
    return all(
        p in scalar for p in method.extension.params
    ) and method.extension.return_type in (*scalar, None)


def _mutate(arguments, rand):
    result = list(arguments)
    if result:
        for i in rand.sample(range(len(result)), rand.randint(1, len(result))):
            x = result[i]
            if type(x) is bool:
                result[i] = not x
            else:
                result[i] = rand.choice(
                    (
                        int32(x + rand.choice((-1, 1, -8, 8))),
                        rand.choice(BOUNDARIES),
                        int32(x ^ (1 << rand.randrange(32))),
                    )
                )
    return tuple(result)


def run_campaign(view: Snapshot, entry: str, config: Config) -> Campaign:
    physical = jvm.AbsMethodID.decode(view.physical[entry])
    if entry in view.unsupported or not supports_signature(physical):
        raise ValueError(
            f"Unsupported campaign for {entry}: {view.unsupported.get(entry, 'signature')}"
        )
    seed = json.dumps([config.seed, entry], separators=(",", ":")).encode()
    rand = random.Random(int.from_bytes(hashlib.sha256(seed).digest()))
    seen = set()
    corpus = []
    trials = []
    for ordinal in range(config.attempts):
        parent = None
        if ordinal < len(BOUNDARIES) or not corpus:
            n = BOUNDARIES[ordinal % len(BOUNDARIES)]
            args = tuple(
                bool(n & 1) if p == jvm.Boolean() else n
                for p in physical.extension.params
            )
        else:
            parent = rand.choice(corpus)
            args = _mutate(trials[parent].execution.arguments, rand)
        execution = execute_scalar(view.bytecode, physical, args, config.limit)
        new = tuple(sorted(set(execution.entry_path) - seen))
        if new:
            corpus.append(ordinal)
            seen.update(new)
        trials.append(Trial(ordinal, parent, new, execution))
    return Campaign(
        entry, view.identity, SCHEMA, engine_identity(), config, tuple(trials)
    )
