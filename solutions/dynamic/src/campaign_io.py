"""Versioned JSON exchange for the independent experiment's local campaign records."""

import hashlib
import json
from dataclasses import asdict

from campaign import SCHEMA, Campaign, Config, Trial
from scalar_execution import Invocation, ScalarExecution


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
                ex["arguments"] = tuple(ex["arguments"])
                ex["calls"] = tuple(
                    Invocation(**{**call, "arguments": tuple(call["arguments"])})
                    for call in ex["calls"]
                )
                trials.append(
                    Trial(
                        trial["ordinal"],
                        trial["parent"],
                        tuple(trial["new_coverage"]),
                        ScalarExecution(**ex),
                    )
                )
            records[key] = Campaign(
                **{**data, "trials": tuple(trials), "config": Config(**data["config"])}
            )
        except (ValueError, TypeError, KeyError):
            continue
    return records
