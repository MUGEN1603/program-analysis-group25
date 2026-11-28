"""Saved results between runs: one JSON file per method, loaded lazily.

See ``docs/storage-design.md`` for the format and the reasons behind it.

Layout::

    <store>/
      .gitignore              # ignores the whole store
      meta.json               # format version, domain, seed, run budget, ...
      callgraph.json          # logical name -> {revision, code_hash, callees}
      methods/<file>.json     # one record per logical method

Every write is atomic (write a temporary file, then ``os.replace``), so a crash
never leaves half a record behind.
"""

import hashlib
import json
import os
import shutil
from collections.abc import Iterator
from pathlib import Path
from tempfile import TemporaryDirectory
from urllib.parse import quote

from program import Program, canonical_json, sha256

FORMAT_VERSION = 1

# Outcome status reported per outcome in the summary.
IMPOSSIBLE = "impossible"
CONFIRMED = "confirmed"
UNCONFIRMED = "unconfirmed"


def default_root() -> Path:
    return Path(os.environ.get("IHA_STORE", ".iha-store"))


def method_filename(logical: str) -> str:
    """A file name for a logical method that is safe on Windows.

    The name stays readable (``:`` and ``/`` are percent-encoded). A short hash of
    the exact name is added because Windows file names ignore case, and two
    methods may differ only in case.
    """
    short = hashlib.sha1(logical.encode("utf-8")).hexdigest()[:8]
    return f"{quote(logical, safe='()[];.$-_')}-{short}.json"


def _write_json(path: Path, obj) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with TemporaryDirectory(dir=path.parent) as staging:
        tmp = Path(staging) / path.name
        with tmp.open("w", encoding="utf-8", newline="\n") as fp:
            json.dump(obj, fp, indent=1, sort_keys=True, ensure_ascii=False)
            fp.write("\n")
        os.replace(tmp, path)


def _read_json(path: Path):
    with open(path, encoding="utf-8") as fp:
        return json.load(fp)


def status_of(summary: dict | None, fuzz: dict | None) -> dict[str, str]:
    """Report each non-``ok`` outcome of a summary as confirmed or unconfirmed.

    An outcome that is not in the summary is impossible and is left out.
    """
    if summary is None:
        return {}
    seen = {run["outcome"] for run in (fuzz or {}).get("runs", [])}
    return {
        o: CONFIRMED if o in seen else UNCONFIRMED
        for o in sorted(summary["outcomes"])
        if o != "ok"
    }


def needs_fuzzing(summary: dict | None) -> bool:
    """The fuzzer only runs on methods whose summary has an outcome other than ``ok``."""
    return summary is not None and any(o != "ok" for o in summary["outcomes"])


def normalise_fuzz(fuzz: dict | None) -> dict | None:
    """``fuzz`` with each distinct call saved once, in a fixed order.

    The fuzzer may make the same call in many runs; the replay check only needs
    it once. Sorting makes the same runs always give the same file. The fuzzer is
    deterministic, so one call with two different results is an error.
    """
    if fuzz is None:
        return None
    results: dict[str, dict] = {}
    for call in fuzz.get("calls", []):
        key = canonical_json([call["callee"], call["args"]])
        old = results.get(key)
        if old is not None and canonical_json(old["result"]) != canonical_json(
            call["result"]
        ):
            raise ValueError(
                f"{call['callee']}{tuple(call['args'])} returned both "
                f"{old['result']} and {call['result']}; the fuzzer must be deterministic"
            )
        results[key] = call
    return dict(fuzz, calls=[results[k] for k in sorted(results)])


def make_record(
    *,
    revision: str,
    code_hash: str,
    summary: dict | None,
    fuzz: dict | None,
) -> dict:
    """A per-method record with ``summary_digest`` and ``status`` filled in."""
    if summary is not None:
        summary = dict(summary, outcomes=sorted(set(summary["outcomes"])))
    fuzz = normalise_fuzz(fuzz)
    return {
        "revision": revision,
        "code_hash": code_hash,
        "summary": summary,
        "summary_digest": sha256(summary) if summary is not None else None,
        "fuzz": fuzz,
        "status": status_of(summary, fuzz),
    }


class Store:
    """The saved results of one run (one approach on one revision).

    Records are read only when asked for and cached in memory; ``put`` writes
    through to disk at once.
    """

    def __init__(self, root: Path | str | None = None):
        self.root = Path(root) if root is not None else default_root()
        self._records: dict[str, dict | None] = {}
        self._callgraph: dict | None = None
        self.reads = 0  # records loaded from disk (for the experiment log)
        self.writes = 0  # records written

    # -- layout --------------------------------------------------------------

    @property
    def methods_dir(self) -> Path:
        return self.root / "methods"

    def path_of(self, logical: str) -> Path:
        return self.methods_dir / method_filename(logical)

    def _init(self) -> None:
        if not (self.root / ".gitignore").exists():
            self.root.mkdir(parents=True, exist_ok=True)
            (self.root / ".gitignore").write_text("*\n", encoding="utf-8")

    def exists(self) -> bool:
        return (self.root / "meta.json").exists()

    # -- meta ----------------------------------------------------------------

    def meta(self) -> dict:
        try:
            meta = _read_json(self.root / "meta.json")
        except FileNotFoundError:
            return {}
        if meta.get("format") != FORMAT_VERSION:
            raise ValueError(
                f"{self.root} has store format {meta.get('format')}, "
                f"expected {FORMAT_VERSION}; delete it and run from scratch"
            )
        return meta

    def set_meta(self, **meta) -> None:
        self._init()
        _write_json(self.root / "meta.json", {**meta, "format": FORMAT_VERSION})

    # -- call graph ----------------------------------------------------------

    def callgraph(self) -> dict:
        """``logical -> {revision, code_hash, callees}``; empty for a new store."""
        if self._callgraph is None:
            try:
                self._callgraph = _read_json(self.root / "callgraph.json")
            except FileNotFoundError:
                self._callgraph = {}
        return self._callgraph

    def hashes(self) -> dict[str, str]:
        return {m: e["code_hash"] for m, e in self.callgraph().items()}

    def set_callgraph(self, program: Program) -> None:
        self._init()
        self._callgraph = program.to_json()
        _write_json(self.root / "callgraph.json", self._callgraph)

    # -- per-method records --------------------------------------------------

    def get(self, logical: str) -> dict | None:
        if logical not in self._records:
            try:
                rec = _read_json(self.path_of(logical))
                self.reads += 1
            except FileNotFoundError:
                rec = None
            self._records[logical] = rec
        return self._records[logical]

    def __contains__(self, logical: str) -> bool:
        return self.get(logical) is not None

    def put(self, logical: str, record: dict) -> None:
        self._init()
        _write_json(self.path_of(logical), {**record, "method": logical})
        self._records[logical] = {**record, "method": logical}
        self.writes += 1

    def delete(self, logical: str) -> None:
        try:
            self.path_of(logical).unlink()
        except FileNotFoundError:
            pass
        self._records[logical] = None

    def logicals(self) -> Iterator[str]:
        """Every logical method with a record (reads the method name from each file)."""
        if not self.methods_dir.exists():
            return
        for file in sorted(self.methods_dir.glob("*.json")):
            yield _read_json(file)["method"]

    def summary(self, logical: str) -> dict | None:
        rec = self.get(logical)
        return rec["summary"] if rec else None

    # -- isolation for the experiments ---------------------------------------

    def copy_to(self, dest: Path | str) -> "Store":
        """A copy of this store at ``dest`` (replacing what is there)."""
        dest = Path(dest)
        source, target = self.root.resolve(), dest.resolve()
        if target.is_relative_to(source) or source.is_relative_to(target):
            raise ValueError(f"Store and destination overlap: {source}, {target}")
        if dest.exists():
            shutil.rmtree(dest)
        if self.root.exists():
            shutil.copytree(self.root, dest)
        return Store(dest)

    def snapshot(self) -> dict[str, dict]:
        """``logical -> {summary_digest, status}`` of every record, for the RQ1 check."""
        out = {}
        for logical in self.logicals():
            rec = self.get(logical)
            out[logical] = {
                "summary_digest": rec["summary_digest"],
                "status": rec["status"],
            }
        return out
