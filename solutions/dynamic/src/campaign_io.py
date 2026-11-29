"""Versioned JSON exchange for the independent experiment's local campaign records."""

import hashlib
import json
from dataclasses import asdict
from pathlib import Path
from tempfile import TemporaryDirectory

from array_values import HeapPosition, IntArray
from campaign import SCHEMA, Campaign, Config, Trial, engine_identity
from scalar_execution import (
    ArrayExecution,
    ArrayInvocation,
    Invocation,
    ScalarExecution,
)


def _checksum(payload):
    return hashlib.sha256(
        json.dumps(payload, sort_keys=True, separators=(",", ":")).encode()
    ).hexdigest()


def encode_records(records):
    payload = {}
    for key, record in records.items():
        data = asdict(record)
        payload[key] = {**data, "checksum": _checksum(data)}
    return json.dumps(payload, sort_keys=True, separators=(",", ":"))


class DirectoryCampaignStore:
    """One atomic, versioned campaign map per revision, configuration and entry set."""

    def __init__(self, folder: Path):
        self.folder = folder

    def path(self, revision, entries, config):
        key = [SCHEMA, engine_identity(), revision, sorted(entries), asdict(config)]
        return self.folder / f"{_checksum(key)}.json"

    def load(self, revision, entries, config):
        try:
            data = self.path(revision, entries, config).read_text(encoding="utf-8")
        except (FileNotFoundError, UnicodeDecodeError):
            return {}
        return decode_records(data)

    def save(self, revision, entries, config, records):
        payload = encode_records(records)
        path = self.path(revision, entries, config)
        path.parent.mkdir(parents=True, exist_ok=True)
        with TemporaryDirectory(dir=path.parent) as staging:
            staged = Path(staging) / path.name
            staged.write_text(payload, encoding="utf-8")
            staged.replace(path)


def _value(data):
    return (
        IntArray(data["ref"], tuple(data["values"])) if isinstance(data, dict) else data
    )


def _observation(data, scalar, array):
    data["arguments"] = tuple(_value(a) for a in data["arguments"])
    data["outcome"] = _value(data["outcome"])
    if scalar is Invocation:
        data["heap_before"] = HeapPosition(**data["heap_before"])
    if data["heap_after"] is not None:
        data["heap_after"] = HeapPosition(**data["heap_after"])
    if "arguments_after" in data:
        if data["arguments_after"] is not None:
            data["arguments_after"] = tuple(_value(a) for a in data["arguments_after"])
        return array(**data)
    return scalar(**data)


def decode_records(text):
    """An incompatible, damaged or incomplete entry becomes a cache miss."""
    try:
        payload = json.loads(text)
    except ValueError:
        return {}
    if not isinstance(payload, dict):
        return {}
    records = {}
    for key, data in payload.items():
        if not isinstance(data, dict) or data.get("schema") != SCHEMA:
            continue
        if data.pop("checksum", None) != _checksum(data) or key != data.get("entry"):
            continue
        try:
            trials = []
            for trial in data["trials"]:
                ex = trial["execution"]
                ex["entry_path"] = tuple(ex["entry_path"])
                ex["calls"] = tuple(
                    _observation(call, Invocation, ArrayInvocation)
                    for call in ex["calls"]
                )
                trials.append(
                    Trial(
                        trial["ordinal"],
                        trial["parent"],
                        tuple(trial["new_coverage"]),
                        _observation(ex, ScalarExecution, ArrayExecution),
                    )
                )
            records[key] = Campaign(
                **{**data, "trials": tuple(trials), "config": Config(**data["config"])}
            )
        except (ValueError, TypeError, KeyError):
            continue
    return records
