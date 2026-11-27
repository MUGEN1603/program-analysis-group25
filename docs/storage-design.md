
## What the final proposal needs from storage

From the *Innovation* paragraphs of the final proposal:

- **Summaries.** For every method m, S(m) = (return(m), outcomes(m)). For an int,
  return(m) is its sign and interval; for an array, nullness and the interval of its
  length; for void, nothing. Outcomes are `ok`, errors such as `divide by zero`, or
  not terminating.
- **Fuzzer runs.** These exist only for methods whose summary has an outcome other
  than `ok`. They use a fixed seed and a fixed number of runs. Each run saves:
  - the arguments,
  - the outcome,
  - **every call the method made, with its arguments and result**.
- **Reported status** for each outcome in the summary:
  - *impossible*: not in the summary
  - *confirmed*: some run triggers it
  - *unconfirmed*: in the summary, but no run triggers it
- **Behaviour-based invalidation**, the contribution:
  - *Summaries:* re-analyse the edited method. If its summary is unchanged, keep
    every other summary. If it changed, re-analyse its *direct* callers and repeat
    the check for each of them.
  - *Fuzzer runs:* rerun the fuzzer on the edited method. Every transitive caller
    with a non-`ok` outcome replays its saved calls that reach the edited method.
    If every replayed call gives the same result, the saved runs are kept.
    Otherwise the fuzzer runs on that caller again.
- **Call-graph invalidation**, the baseline: re-analyse and re-fuzz the edited method
  and every transitive caller.
- **RQ2:** the target is a **10× speedup over call-graph invalidation on a larger
  program**, built from copies of our methods with different constants.

The RQ4 generated tests from the first draft are gone. "Recorded calls and their
check" replaces them in the timeline.

## Decision

**Use JSON files: one file per method, loaded lazily. Use no database, and don't
put everything in one file.**

The first draft of this note proposed loading one store into memory and saving all
of it at the end of each run. The larger program and the recorded calls rule that
out. With 1,000 methods × 1,000 runs × a few calls per run, a single file grows to
millions of call records. Loading and rewriting all of it on every run would take
up most of the time saved, and would work against the 10× target. Behaviour-based
invalidation only touches the edited method and some of its callers. The store
should match that: read only those records, and write only those records.

| Concern | One file per method (chosen) | One big JSON | SQLite |
|---|---|---|---|
| Reads only the affected methods | Yes | No (loads everything) | Yes |
| Cost on the larger program | Proportional to work done | Proportional to whole program | Proportional to work done |
| Debugging RQ1 (incremental vs full) | `diff -r` two folders | `diff` | Needs dumps |
| Data Availability / git | Readable | Readable | Binary |
| Code needed | Small | Smallest | Schema + SQL |

SQLite would also work. It's the fallback if the number of files turns out to be a
problem. All access goes through one `Store` class, so switching only changes that
class.

## Keys: logical name + normalised code hash

JPAMB has one version per method, so revision k of `m` is the separate method `mRevk`.

1. **Logical name.** Strip `Rev<k>`. For example, `Incremental.pageSizeRev1:(I)I`
   becomes `Incremental.pageSize:(I)I`. Records are stored under the logical name,
   and each record remembers which revision method produced it. The copies for the
   larger program need their own naming rule as well. Agree it with whoever
   generates them (e.g. `mCopy3Rev1`, where the copy number is part of the logical
   name).
2. **Normalised code hash.** `callerRev1` calls `helperRev1`, so its bytecode
   differs from `callerRev0` even when the caller wasn't edited. Before hashing the
   opcodes from `target/decompiled/**.json`, rewrite every invoked method name to
   its logical name. This decides which methods count as edited, so share it with
   the *Diff and call graph* task rather than building it twice.

## Layout

```
<store>/
  meta.json               # format version, domain, seed, run budget, jpamb commit
  callgraph.json          # logical name -> {revision, code_hash, callees: [...]}
  methods/<logical>.json  # one record per method: summary + fuzz
```

`callgraph.json` is small, so it's always loaded. Callers come from inverting
`callees`. The per-method files are opened only when the invalidation needs them.

### Per-method record

```json
{
  "revision": "jpamb.cases.Incremental.pageCountRev0:(II)I",
  "code_hash": "sha256:...",

  "summary": {
    "return": {"kind": "int", "sign": [0, 1], "interval": [0, 2147483647]},
    "outcomes": ["assertion error", "divide by zero", "ok"]
  },
  "summary_digest": "sha256:...",

  "fuzz": {
    "seed": 0,
    "budget": 1000,
    "runs": [
      {"args": [95, 10], "outcome": "ok"},
      {"args": [-1, 10], "outcome": "assertion error"}
    ],
    "calls": [
      {"callee": "jpamb.cases.Incremental.pageSize:(I)I",
       "args": [10], "result": {"outcome": "ok", "value": 10}}
    ]
  },

  "status": {"assertion error": "confirmed", "divide by zero": "unconfirmed"}
}
```

Details:

- **`summary`.** `return` is one of:
  - `{"kind":"int", sign, interval}`
  - `{"kind":"array", "null": bool, "length": {...}}`
  - `{"kind":"void"}`
  - `{"kind":"bot"}` (the method never returns)

  `outcomes` is sorted, so equal summaries give equal JSON.
- **`summary_digest`.** A sha256 of the canonical JSON of `summary`. Comparing two
  digests is the "is the new summary equal to the saved one" check.
- **`fuzz`.** `null` when the summary has only `ok`, because then the fuzzer doesn't
  run.
- **`fuzz.calls`.** Stored as a deduplicated set of (callee, args) → result, not
  repeated for every run. The replay check only needs each distinct call once. That
  makes the file smaller and the check faster, which matters for the 10× target.
  `result` holds both the outcome and the value, because a callee can also fail
  (for example divide by zero inside the callee).
- **`status`.** Derived from `summary` and `runs`. It's stored so RQ1 can compare
  the reported outcomes directly between approaches.

## Points to raise with the group

1. **Record only direct calls.** "Every call the method made" could mean nested
   calls too. Direct calls from the fuzzed method's own frame are enough: in our
   scope methods are functional (static, no field writes), so m's run depends only
   on its arguments and the results of its direct calls. Replaying m's direct call
   `a(x)` in the new revision already runs whatever `a` calls in turn. A call
   "reaches the edited method e" when its callee is e, or calls e transitively. The
   call graph answers that.
2. **The old revision doesn't need to be replayed.** The proposal replays saved
   calls "in the old and the new revision". The saved `result` *is* the old
   revision's result, because the fuzzer is deterministic, so only the new revision
   needs running. This halves the replay cost. The paper can still describe it as
   comparing old and new.
3. **Summaries are computed per method, with any input.** The proposal says "a
   summary covers all possible arguments, so all calls to a method share it". The
   current `AbstractInterpreter` analyses callees inside the caller's run, using
   the caller's arguments. A summary that can be stored and reused needs every
   method analysed as its own entry point with any arguments, and callers have to
   use the callee's saved summary at call sites. This affects how the summaries
   owner builds the analysis, so settle it early.
4. **Determinism.** Saved fuzz runs are only valid if the fuzzer with the same seed
   repeats them exactly. That means the seed is per method (not one global random
   stream) and coverage is tracked only inside the method being fuzzed. Both are
   stated in the proposal, so the fuzzer owner just needs to keep them.

## Run isolation for the experiments

For each edit e and approach A in {full, call-graph, behaviour-based}:

1. Copy the store from the revision before e into `stores/<A>/<edit>/`.
2. Run A on it. The store is updated in place.
3. RQ1: `summary`, `summary_digest` and `status` of every method must be equal
   across the three approaches. Timing goes in a separate log, not in the records.

RQ2 also counts how many methods each approach analyses and fuzzes. Log that per
edit in the experiment CSV, not in the store.

## Implementation notes (for when we start)

- **Canonical JSON** for hashing: `json.dumps(obj, sort_keys=True, separators=(",", ":"))`.
- **Atomic writes:** write to `file.tmp`, then `os.replace`.
- **Location:** default `./.iha-store/` (gitignored), overridable with `IHA_STORE`.
  The repo is inside OneDrive, and syncing many small files during an experiment
  is slow and can lock them, so run experiments in a non-synced temp directory.
- **Round-trip for abstract values:** add `to_json`/`from_json` for `SignInterval`,
  `Ref` and `Bot`, with a property test.

## Where to start (order)

1. Agree on the per-method record above with the summaries owner and the fuzzer
   owner. It's the interface between all three parts. Points 1–4 above are the agenda.
2. Write logical names and the normalised code hash, together with the *Diff and
   call graph* owner.
3. Build the `Store` class (lazy per-method load, atomic save, copy for isolation),
   then connect it once the summaries and fuzzer produce real records.
