# Gaurav Pandey · Dynamic analysis progress

These notes describe the 18 November snapshot. See the [current coding handoff](INDEPENDENT_HANDOFF.md) for implementation details and reproduction commands.

18 November 2026. Team checkout at `957d2e6`. All changes are local and uncommitted. The work folder is `program-analysis-group25/solutions/dynamic/`.

The first milestone established the replay rule on a controlled Listing 1 fixture. This milestone connects that rule to the team's decoded JVM bytecode. Four pagination methods now run on supplied inputs with a shared instruction budget. The executor records the outer input, actual callee arguments, call sites, parent invocations, return values and exceptions. The main outstanding deliverable is the coverage-guided campaign that chooses the next input and decides reuse across **all** trials of an eligible caller.

## What the new code demonstrates

For `lastPageItemsRev0(95, 10)`, the runner returns **5 after 95 instructions**. The entry visits instruction indices 0 through 10. The table gives the six static-method invocations in entry order. A parent number identifies a particular earlier invocation, even when the same method runs several times.

| Call | Parent | Site in parent | Callee | Actual arguments | Returned |
|---:|---|---:|---|---|---:|
| 0 | Entry | 2 | pageCountRev0 | (95, 10) | 10 |
| 1 | 0 | 9 | pageSizeRev0 | (10) | 10 |
| 2 | Entry | 9 | itemsOnPageRev0 | (9, 95, 10) | 5 |
| 3 | 2 | 2 | pageCountRev0 | (95, 10) | 10 |
| 4 | 3 | 9 | pageSizeRev0 | (10) | 10 |
| 5 | 2 | 16 | pageSizeRev0 | (10) | 10 |

Peter and Magni can inspect the [saved nested trial](tests/fixtures/pagination_trial.json). Its instruction counts cover decoded program instructions across all frames. Assertions run enabled, and the built-in assertion constructor consumes one modeled instruction. On cutoff, open invocations keep their arguments and have an unknown end and outcome. The CLI can emit every method-qualified instruction. The saved trial retains the entry path and the nested call events.

**One edit, two decisions.** In a temporary copy of the decoded bytecode, the test changes the default page size for a nonpositive request from 10 to 11. Both versions can still return every integer from 1 through 50. For each row below, the test also executes the edited caller from scratch.

| Saved caller input | Replayed helper input | Old → new helper value | Decision for this trial | Old → fresh caller value |
|---|---|---|---|---|
| pageCount(95, 10) | (10) | 10 → 10, same instruction cost | Reuse | 10 → 10 |
| pageCount(95, 0) | (0) | 10 → 11 | Rerun | 10 → 9 |

For the reused row, the entry path, total cost and call records also match the fresh execution. The replay rule assumes the same caller, global limit and entry-frame guidance policy. It verifies the old record and requires the new helper to return the same integer at the same instruction cost. Its decision covers one trial. Under the proposal, a mismatch in any relevant trial requires a fresh campaign for the eligible caller.

A separate two-edit test introduces a call to recursive `gcd` under the helper. The first edit preserves the caller's value of 10, but changes its dependencies, so replay requests a rerun. The refreshed trace records both gcd invocations. Editing gcd next changes the fresh caller result to 19. These are engineering edits in temporary snapshots. The official revision-history experiment is still pending.

## Files and ownership

| Path under this folder | Purpose |
|---|---|
| [src/dynamic.py](src/dynamic.py) | Shared instruction executor, signed JVM integer arithmetic, branches, static calls and returns, assertion handling, and the bounded `execute_scalar` entry point. The existing command-line entries still work on the demonstrated methods. The starter input generator's upper bound is now the largest signed JVM integer. |
| [src/scalar_execution.py](src/scalar_execution.py) | Loads a revision's static integer methods by descriptor, checks for unsupported exception handlers, tracks nested calls and converts eligible observations into direct-leaf replay evidence. The caller supplies the revision identity and physical-to-logical method map. |
| [src/recorded_calls.py](src/recorded_calls.py) | First milestone's immutable scalar records and comparison of old, saved and new observations. The real executor now shares its integer-argument validation. |
| [tests/test_scalar_execution.py](tests/test_scalar_execution.py) | Real bytecode, exact cutoffs, Java comparison, trace reconstruction, and fresh executions after edits. |
| [tests/fixtures/PaginationOracle.java](tests/fixtures/PaginationOracle.java) | Independent result oracle invoking the four checked-in Java methods with assertions enabled. |
| [tests/test_recorded_calls.py](tests/test_recorded_calls.py) and [Listing 1 handoff](tests/fixtures/listing_one_replay.json) | Earlier controlled-runner tests and the serialized example decision. |

## Verification

| Check | Observed result |
|---|---|
| Dynamic suite | **59 passed**. This includes the 30 earlier tests and 29 new test cases. |
| Java differential test | **972/972 agreed** on exact integer return or assertion outcome. The grid comprises 12 page-size, 120 page-count, 120 last-page and 720 items-on-page cases. Inputs include negative counts, zero, page boundaries and both signed integer extremes. |
| Step limits | For the 95-instruction nested example, every limit from 0 through 94 cuts off with the expected completed and open invocations. Limit 95 completes. A separate test distinguishes an actual assertion throw from a cutoff one instruction earlier. |
| Reproducibility | Four supplied-input records matched byte-for-byte in two fresh Python processes with different hash seeds and opposite method order. Campaign input generation is a separate outstanding check. |
| Test sensitivity | In temporary copies, the tests detected all six deliberate defects in argument order, entry coverage, fuel, call end time, assertion timing and signed division. |
| Existing integration | The installed interpreter completed both a normal and an assertion path during this work. The starter analysis reported `ok;found` for pageSize. Automated tests parse and apply the interpreter trace edits for three paths. |
| Combined repository and dynamic suites | **183 passed, 4 skipped, 3 failed.** The three failures are the pre-existing CLI health checks. I compared their diagnostics with the baseline and found the identical set of 66 missing experiment identifiers. |
| Peter's incremental suite | **131 passed** in a separate run using the incremental solution on the import path. This checks compatibility of the checkout. Connecting its results to the dynamic driver remains open. |
| Code checks | Ruff lint and formatting passed on the dynamic source and tests. |

**Coverage of the team's 20 Rev0 methods.** I checked all 66 annotations in the team's case list at a limit of 200 instructions per execution. This check compares outcome labels. The Java differential test above provides the stronger exact-value check for the four pagination methods.

| Outcome across the 66 annotations | Count | Interpretation |
|---|---:|---|
| Matched the declared terminal outcome | 32 | Seven methods matched all their annotations. Three more matched some. |
| Reached the step limit | 2 | Both cases carry the `*` annotation, for digitCount(5, 1) and width(7, 1). The bounded result is inconclusive about nontermination. |
| Unsupported call during an integer execution | 6 | Five reached the void checkDate helper and one reached the boolean isLeap helper. |
| Entry signature outside this scalar runner | 26 | Eight entry methods require arrays, booleans or a void return. |

## What remains in Gaurav's 21-share allocation

The following status describes evidence available in this checkout. Shares are the proposal's contribution weights. They do not give an elapsed-time or grade percentage.

| Contribution | Shares | Evidence available | Remaining acceptance evidence |
|---|---:|---|---|
| Coverage-guided fuzzing (ICF) | 9 | Real bounded execution, entry coverage and nested observations. Four of 20 team methods have exact Java comparisons here. | Implement a method-local deterministic campaign with fixed seed and trial budget, corpus admission on new entry coverage, mutation and witness retention. Broaden supported signatures and exercise the graph fixtures. Compare ordered inputs, coverage and witnesses across processes. |
| Optimization (EOP) | 4 | Both replay decisions agree with fresh executions for the direct integer-leaf edit. New nested dependencies trigger a conservative rerun. | Validate whole campaigns across revisions. Key stored records by revision, configuration and schema. Account for replay and storage cost. Measure skipped campaigns and total elapsed time against cold and call-graph baselines with Magni. |
| Analysis integration (NAN) | 3 | The executor exports direct-leaf evidence and reasoned trial decisions. | Consume Peter's current eligibility and Vaibhav's affected entries and method maps. Recompute changed entries, aggregate all relevant trials for a caller and report impossible, confirmed or unconfirmed per outcome. Compare every answer with a cold run. |
| Abstraction integration (NAB) | 2 | The scalar runtime provides concrete observations for boundary tests. | With Peter, verify exclusions and possible outcomes at sign/interval boundaries and establish array nullness, length, mutation and alias behavior. |
| Paper (PWP) | 2 | Reproducible examples and counts are available in this report. | Write the method and limitations section and report measured consistency, timing and edit-category results from the agreed experiment. |
| Related work (PRW) | 1 | A completed contribution is unverified in this checkout. | Agree on one paper with the related-work leads and write the comparison explaining what gets reused and how it is invalidated. |

**Remaining evaluation size.** Sixteen of the 20 Rev0 methods still need the independent exact-value Java check used for pagination. Zero of the proposal's 100 official edits have a three-mode comparison here. The official edit manifest and enlarged-program measurements were unavailable in this checkout. The six contribution rows each have outstanding acceptance work.

**Next milestone.** Run a deterministic campaign on the validated pagination family. Count initial inputs and duplicates toward the trial budget, use only entry-frame coverage for corpus admission, and keep the first witness per outcome. The acceptance test should reproduce the entire ordered campaign in fresh processes, then compare reuse and rerun with a cold campaign on each demonstrated edit. Keep the real nested record as the storage handoff while the direct-leaf rule conservatively reruns deeper changes.

## Reproduce locally

Use the documented audit environment on Gaurav's Mac. These checks ran with Python 3.13.7 and OpenJDK 25.0.1. Start in the team repository so JPAMB can locate the bytecode.

```sh
cd "$HOME/Desktop/Group25-Project/program-analysis-group25"
session="$HOME/Documents/Codex/2026-11-12/github-plugin-github-openai-curated-remote"
bin="$session/work/local-audit/env/bin"
export PATH="$bin:$PATH"
export PYTHONPATH="$PWD/src:$PWD/solutions/dynamic/src"
export PYTHONDONTWRITEBYTECODE=1

"$bin/python" -m pytest -q -p no:cacheprovider solutions/dynamic/tests
"$bin/python" -m pytest -q -p no:cacheprovider tests solutions/dynamic/tests
"$bin/dynamic-interpreter" 'jpamb.cases.Incremental.lastPageItemsRev0:(II)I' '(95, 10)' 200
PYTHONPATH="$PWD/src:$PWD/solutions/incremental/src" "$bin/python" -m pytest -q -p no:cacheprovider solutions/incremental/tests
```

The following command prints the nested record using the same exports and working directory.

```sh
"$bin/python" - <<'PY'
import json
from dataclasses import asdict
import jpamb
import jvm
from dynamic import execute_scalar
from scalar_execution import ScalarBytecode

snapshot = ScalarBytecode(*jpamb.setup(), revision="team-957d2e6")
entry = jvm.AbsMethodID.decode("jpamb.cases.Incremental.lastPageItemsRev0:(II)I")
print(json.dumps(asdict(execute_scalar(snapshot, entry, (95, 10), 200)), indent=2))
PY
```
