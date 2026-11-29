"""Method-local coverage-guided campaigns for the bounded scalar interpreter."""

import hashlib
import json
import random
import sys
from dataclasses import dataclass
from functools import cache
from pathlib import Path

from array_values import INT_ARRAY, IntArray, supports_signature
from campaign_snapshot import Snapshot
from dynamic import execute_scalar, int32
from scalar_execution import ScalarExecution

import jvm

SCHEMA = 3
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
            "array_values.py",
            "hybrid.py",
            "campaign_replay.py",
            "campaign_io.py",
            "dynamic.py",
            "scalar_execution.py",
            "recorded_calls.py",
            "campaign_snapshot.py",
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


def _starting_input(params, index):
    n = BOUNDARIES[index]
    # Exercise default-initialized array elements across multiple iterations.
    array_seeds = (None, (), (0,) * 4, (-1, 1), (0, 1, 2))
    array = array_seeds[index]
    args = []
    for position, param in enumerate(params):
        if param == INT_ARRAY:
            # Seed aliasing if there are multiple array parameters.
            args.append(IntArray(0 if array is None else 1, array or ()))
        elif param == jvm.Boolean():
            args.append(bool(n & 1))
        elif INT_ARRAY in params:
            # Stagger scalar bounds so long arrays also see small indices.
            args.append(BOUNDARIES[(index + position) % len(BOUNDARIES)])
        else:
            args.append(n)
    return tuple(args)


def _mutate(arguments, rand):
    result = list(arguments)
    if result:
        for i in rand.sample(range(len(result)), rand.randint(1, len(result))):
            x = result[i]
            if isinstance(x, IntArray):
                # A mutation creates a distinct input array or a null reference.
                values = rand.choice(
                    (None, (), x.values[:7] + (rand.choice(BOUNDARIES),), x.values[1:])
                )
                ref = (
                    max((a.ref for a in result if isinstance(a, IntArray)), default=0)
                    + 1
                )
                result[i] = IntArray(ref if values is not None else 0, values or ())
            elif type(x) is bool:
                result[i] = not x
            else:
                result[i] = rand.choice(
                    (
                        int32(x + rand.choice((-1, 1, -8, 8))),
                        rand.choice(BOUNDARIES),
                        int32(x ^ (1 << rand.randrange(32))),
                    )
                )
    refs = {}
    for i, x in enumerate(result):
        if isinstance(x, IntArray) and x.ref:
            result[i] = IntArray(refs.setdefault(x.ref, len(refs) + 1), x.values)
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
    # Use only entry literals. A callee edit must not alter an unchanged
    # caller's mutation schedule when its observed executions are equivalent.
    constants = sorted(
        {
            op["value"]["value"]
            for op in view.methods[entry]["code"]["bytecode"]
            if op["opr"] == "push" and (op.get("value") or {}).get("type") == "integer"
        }
        - set(BOUNDARIES)
    )
    literal_mutations = [
        (position, value)
        for value in constants
        for position, param in enumerate(physical.extension.params)
        if param == jvm.Int()
    ]
    for ordinal in range(config.attempts):
        parent = None
        if ordinal < len(BOUNDARIES) or not corpus:
            args = _starting_input(physical.extension.params, ordinal % len(BOUNDARIES))
        else:
            parent = rand.choice(corpus)
            args = trials[parent].execution.arguments
            mutation = ordinal - len(BOUNDARIES)
            if mutation % 2 == 0 and mutation // 2 < len(literal_mutations):
                i, value = literal_mutations[mutation // 2]
                args = (*args[:i], value, *args[i + 1 :])
            else:
                args = _mutate(args, rand)
        execution = execute_scalar(view.bytecode, physical, args, config.limit)
        new = tuple(sorted(set(execution.entry_path) - seen))
        if new:
            corpus.append(ordinal)
            seen.update(new)
        trials.append(Trial(ordinal, parent, new, execution))
    return Campaign(
        entry, view.identity, SCHEMA, engine_identity(), config, tuple(trials)
    )
