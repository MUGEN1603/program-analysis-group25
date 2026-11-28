"""Lossless campaign checkpoints in the team's per-method Store."""

import json
from dataclasses import asdict

from campaign import SCHEMA, engine_identity
from campaign_io import decode_records, encode_records
from program import code_hash, sha256
from store import Store, make_record


def _summary(value):
    if value is None:
        return None
    result = value["returns"]
    if result == "void":
        abstract = {"kind": "void"}
    elif result == "no normal return":
        abstract = {"kind": "bot"}
    elif "nullable" in result:
        abstract = {
            "kind": "array",
            "null": result["nullable"],
            "length": {
                "kind": "int",
                "sign": result["length_signs"],
                "interval": result["length"] if result["length_signs"] else None,
            },
        }
    else:
        abstract = {
            "kind": "int",
            "sign": result["signs"],
            "interval": result["interval"] if result["signs"] else None,
        }
    return {"return": abstract, "outcomes": value["outcomes"]}


def _fuzz(view, record):
    encoded = json.loads(encode_records({record.entry: record}))[record.entry]
    runs, calls = [], []
    for trial in encoded["trials"]:
        ex = trial["execution"]
        outcome = ex["outcome"]
        runs.append(
            {
                "args": ex["arguments"],
                "outcome": outcome if isinstance(outcome, str) else "ok",
            }
        )
        # The compact index is for comparable direct scalar leaves. The campaign
        # retains every occurrence, cost, heap effect, cutoff and nested call.
        for call in ex["calls"]:
            logical = view.logical.get(call["method"])
            if (
                call["parent"] is None
                and call["end"] is not None
                and logical in view.methods
                and logical not in view.heap_methods
                and not view.graph[logical]
                and type(call["outcome"]) is int
                and all(type(a) is int for a in call["arguments"])
            ):
                calls.append(
                    {
                        "callee": logical,
                        "args": call["arguments"],
                        "result": {"outcome": "ok", "value": call["outcome"]},
                    }
                )
    return {
        "seed": record.config.seed,
        "budget": record.config.attempts,
        "runs": runs,
        "calls": calls,
        "campaign": encoded,
    }


class TeamCheckpoint:
    def __init__(self, folder, view, selected, config, policy):
        self.view = view
        self.config = config
        self.metadata = {
            "snapshot": view.identity,
            "engine": engine_identity(),
            "schema": SCHEMA,
            "config": asdict(config),
            "policy": policy,
            "selected": sorted(selected),
        }
        self.store = Store(folder / sha256(self.metadata).removeprefix("sha256:"))

    def load(self, eligible):
        if self.store.meta().get("campaign_checkpoint") != self.metadata:
            return {}
        result = {}
        for key in eligible:
            try:
                record = self.store.get(key)
                if not isinstance(record, dict) or not isinstance(
                    record.get("fuzz"), dict
                ):
                    continue
                data = record["fuzz"].get("campaign")
                result.update(decode_records(json.dumps({key: data})))
            except (ValueError, UnicodeError):
                continue
        return result

    def save(self, summaries, records, classifications):
        for key, summary in summaries.items():
            code = self.view.methods[key]["code"]
            row = make_record(
                revision=self.view.physical[key],
                code_hash=code_hash(code) if code is not None else sha256(None),
                summary=_summary(summary),
                fuzz=_fuzz(self.view, records[key]) if key in records else None,
            )
            row["classification"] = classifications[key]
            self.store.put(key, row)
        self.store.set_meta(
            seed=self.config.seed,
            budget=self.config.attempts,
            campaign_checkpoint=self.metadata,
        )
