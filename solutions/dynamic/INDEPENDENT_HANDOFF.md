# Group 25 independent coding handoff

## Affected call replay

The comparison driver uses the union of callers in both revision graphs. For an
unchanged eligible entry it replays each affected direct call on the operands
recorded by that trial. Replay starts with the remaining instruction budget,
original array references and allocation usage. A return or exception, elapsed
instructions, writes to argument arrays, and allocation counts must agree.
When they do, the new nested call records replace the old ones. A changed or
incomplete observation reruns the whole campaign. Schema 3 invalidates older
records that lack allocation evidence.

Run `python -m pytest -q solutions/dynamic/tests/test_call_replay.py solutions/dynamic/tests/test_listing_campaign.py`
with the import path below. The two-edit tests also load the serialized first
update before checking the next edit against a fresh campaign.

## Team storage update, 28 November 2026

The integration includes team revision `9780560`. From the checkout root, run
the comparison with Python 3.13 and the project dependencies installed.

```sh
export PYTHONPATH="$PWD/src:$PWD/solutions/dynamic/src:$PWD/solutions/incremental/src"
store_dir="$(mktemp -d)"
python -m campaign_experiment pagination --all-team-entries --policy potential --team-store "$store_dir"
```

`--team-store` writes the selected methods' summaries and classifications through
the team's per-method `Store`. The report's `team_checkpoint` identifies the
directory for the new revision. Each fuzzed entry retains its full ordered
campaign under `fuzz.campaign`. The smaller `fuzz.calls` index contains
comparable direct integer-leaf returns. The next comparison can load the full
campaign when its old snapshot, selection, policy and campaign configuration match.
The comparison checks all three modes against fresh results before saving.

The current fuzzer uses entry bytecode literals for integer mutations and
staggers integer bounds for mixed array/scalar inputs. Incremental static
reuse checks the methods the interpreter visited from each entry. A change to
a visited callee triggers fresh analysis even when its standalone summary agrees.

## Independent baseline, 27 November 2026

The measurements and implementation details below describe the earlier independent checkout.

## First edit and decision

Changing the default page size for nonpositive requests from 10 to 11 modified one method. The union of callers in the two complete decoded snapshots contained exactly four logical IDs.

```text
jpamb.cases.Incremental.itemsOnPage:(III)I
jpamb.cases.Incremental.lastPageItems:(II)I
jpamb.cases.Incremental.pageCount:(II)I
jpamb.cases.Incremental.pageSize:(I)I
```

The following two controlled campaigns use the actual bytecode executor. Each row compares the whole resulting record with a fresh run of the same two-input policy.

| Saved pageCount inputs in order | Old caller outputs | Fresh caller outputs | Replay result |
|---|---|---|---|
| (95, 10), (95, 0) | 10, 10 | 10, 9 | Reran both trials. The first helper call returned 10 in seven instructions in both revisions. The second returned 10 then 11 in four instructions. |
| (95, 10), (95, 20) | 10, 5 | 10, 5 | Reused both trials. Each helper replay matched its saved return and cost. |

The updated records, including entry coverage and nested calls, equaled the fresh records in both cases. The bundle contains the actual inputs, replay outputs, costs, deciding trial and complete-campaign comparisons. [Two-input decision log](../../reports/independent/two-input-decisions.json)

## Reproduce on the Mac

The Desktop main was `957d2e6`, with zero local-only commits, 26 missing team commits and nine working-tree files. The remote lookup failed DNS resolution. The verified fetched team base was `d7f32cb3e8e26e8882bebd7783d42c239fef26bc`. Vaibhav's source feature tip was `1ff5c28a84612193f9d83363305f52b34bc018ce`. Its three commits retain their authorship. The nine Desktop files are preserved at `2896d9a`. The code and export command used for the recorded results are at `fbb9ff81bc91f4b0d46eae7fc4425dda8bf9c3bb`.

```sh
cd "$HOME/Documents/Group25-work/hybrid.cwKe6L"
audit_bin="$HOME/Documents/Codex/2026-11-12/github-plugin-github-openai-curated-remote/work/local-audit/env/bin"
"$audit_bin/python" solutions/dynamic/reproduce.py
```

The command sets its source paths, runs the focused tests, writes two fresh-process campaign files, and compares three modes in seven configurations with five paired repetitions per configuration. It writes to `reports/independent`. Use `--output DIR` for another destination. The run used Python 3.13.7 and OpenJDK 25.0.1. [Reproduction script](reproduce.py) · [Focused test output](../../reports/independent/focused-tests.txt) · [Paired measurements](../../reports/independent/paired-runs.json)

For a single comparison from the checkout root, set the source paths once. The same command accepts other complete JVM2JSON folders and logical IDs.

```sh
export PYTHONPATH="$PWD/src:$PWD/solutions/dynamic/src:$PWD/solutions/incremental/src"
"$audit_bin/python" -m campaign_experiment pagination --traces
"$audit_bin/python" -m campaign_experiment pagination --all-team-entries --policy potential
listing=solutions/dynamic/tests/fixtures/listing_one
"$audit_bin/python" -m campaign_experiment compare "$listing" "$listing" \
  --before-revision 0 --after-revision 1 --entry 'ListingOne.caller:(I)I' \
  --entry 'ListingOne.helper:(I)I' --policy potential --traces
```

## Guidance and reuse

A campaign starts with 0, 1, −1, the smallest signed Java integer and the largest. The generator takes the experiment seed and the descriptor-qualified logical ID, encodes them as JSON, hashes with SHA-256 and initializes a local PRNG. Only new instruction coverage in the entry invocation admits an input to the ordered corpus. Later trials select an admitted input and mutate one or more argument positions. Duplicates consume attempts. The default is 24 trials and 200 instructions per trial.

In the default page-count experiment, zero-based trial 2, input `(-1, -1)`, added entry instructions 4, 5, 6 and 7. Trial 5 selected trial 2 and generated `(0, -9)`. Two fresh processes reversed method order and used Python hash seeds 1 and 987. Their complete serialized records had the same SHA-256, `f5ed149739d2b458e8f6781bf29f3fb7f70ff8a9f384795c3f40b7a7619c8f81`. [First fresh run](../../reports/independent/fresh-1.json) · [Second fresh run](../../reports/independent/fresh-2.json)

The driver maps logical IDs to physical implementations in each snapshot. It traverses direct predecessors from both graphs, evicts removed or ineligible records and schedules each eligible method once. Version-suffix views reject incomplete selections. Across separately stored revision numbers, missing methods require carry-forward or an explicit list of intentional removals.

Behavioural replay covers one edited pure integer leaf. It checks each reached call on its recorded operands against the old and new code, including instruction cost. A single mismatch restarts the whole eligible campaign. A completed zero-call trial can be reused. Nested affected calls, unverified old observations, exceptions on affected trials, cutoffs and affected heap-dependent campaigns trigger fresh execution. Unknown external dispatch, mutable fields and unsupported class initializers produce explicit scope results. Schema, source identity, snapshot, entry, configuration and record integrity participate in cache validation. [Scheduler and replay](src/hybrid.py) · [Campaign exchange format](src/campaign_io.py)

Bounded execution covers integers, booleans, void and one-dimensional integer arrays. Array records preserve contents, nulls, reference identities and caller-visible changes. The campaign limits array allocation to 4,096 integer cells per trial. Hitting that bound records unsupported execution. An instruction cutoff records an inconclusive trial. Rerunning an affected array campaign retains fresh evidence for later edits. [JVM differential and alias tests](tests/test_array_campaigns.py)

## Agreement and measured work

Four distinct engineering edits were evaluated. The seven configurations include two pagination edits and both successive Listing 1 edits. All 35 paired comparisons agreed with fresh results. The reporting unit is a selected logical method on one edited snapshot under a single configuration. The comparison covers ordered trial records, input ancestry, coverage, costs, witnesses, calls and available static summaries. Static eligibility under `potential` admits a possible error or an unknown summary. Under `all`, every selected executable entry receives a campaign. Each comparison uses the same policy in all three modes.

| Configuration | Selected | Full campaigns run | Graph run / reuse | Behaviour run / reuse | Old and new leaf executions |
|---|---:|---:|---:|---:|---:|
| Pagination default edit, dynamic validation | 5 | 5 | 4 / 1 | 4 / 1 | 2 |
| Pagination equivalent upper bound, two starting inputs | 5 | 5 | 4 / 1 | 3 / 2 | 4 |
| Pagination default edit, all Rev0 methods, static eligibility | 20 | 16 | 3 / 13 | 3 / 13 | 2 |
| Listing 1 Rev0 → Rev1, dynamic validation | 3 | 3 | 3 / 0 | 3 / 0 | 2 |
| Listing 1 Rev0 → Rev1, static eligibility | 3 | 2 | 2 / 0 | 2 / 0 | 0 |
| Listing 1 Rev1 → Rev2, static eligibility | 3 | 0 | 0 / 0 | 0 / 0 | 0 |
| Listing 1 Rev0 → Rev1, one zero input | 3 | 3 | 3 / 0 | 2 / 1 | 0 |

The preserving edit rewrites the integer branch `requested <= 50` as `requested < 51`. Four successful helper executions verified the two reached calls in the reused page-count campaign. The default edit changes an observed value. On the 20-method run, five of the sixteen eligible campaign records contained inconclusive trials, comprising eight unsupported allocation attempts and seventeen instruction cutoffs. Both incremental modes reproduced those records exactly. [Boundary edit](../../reports/independent/boundary.json) · [All 20 methods](../../reports/independent/all-20.json)

Across five local repetitions of the 20-method update, median elapsed times were 85.57 ms full, 60.50 ms graph and 60.28 ms behaviour. The median paired graph-to-behaviour ratio rounded to 1.00. The interval includes snapshot loading, graph work, JSON record I/O, eligibility analysis, dynamic work and report classification. The timed reference adapter computes fresh static results in every mode. The runner executes full, graph and behaviour in that order. A larger-program speedup and the planned paired significance test remain team experiments.

## Findings for the paper

**Listing 1.** The Java oracle and bounded executor return 2, divide by zero, and return 10 for `caller(1)` in successive revisions. The separately analyzed helper returns the interval [1, 5], [1, 5], then [2, 5]. With fresh static analysis of the caller, Peter's current interpreter passes the positive argument constraint into the helper and excludes division by zero in Rev0. Rev1 therefore makes this caller newly eligible. Its first positive trial confirms the error. Rev2 excludes it again. This differs from the draft's Rev0 “unconfirmed” example, which assumes the caller consumes the standalone helper summary. A propagation rule that stops solely because that standalone summary stayed equal would miss this change in the current interpreter. [Real static Rev0–Rev1](../../reports/independent/listing-static-01.json) · [Real static Rev1–Rev2](../../reports/independent/listing-static-12.json)

**Input domain.** The current static CLI starts array parameters non-null. A first comparison against nullable fuzz inputs exposed three concrete null-pointer witnesses on `lcmOf`, `prefixSums` and `rangeSum`. The independent adapter now initializes the real reference domain with nullable entry arrays before running Peter's interpreter. All three errors are admitted and confirmed under that shared domain. A separate product-domain check narrows a divisor using `x != 0` and excludes zero while the interval still spans both signs. [Original discrepancy capture](../../reports/independent/native-nonnull.json) · [Reference and reporting tests](tests/test_handoff.py)

**Validation.** The focused suite grew from 75 to 129 passing tests. It covers diamonds, recursion, lost edges, removals, overloads, physical renaming, repeated calls with different operands, failed old replay, instruction-cost drift, schema and configuration mismatch, conditional zero-call reuse, and a newly introduced dependency edited again. JVM checks include the original 972 pagination comparisons, 18 boolean/void comparisons, 90 array comparisons, 45 Listing 1 comparisons and exact outcomes for all 64 terminating team annotations. At fuel 200 the executor matched 62 of all 66 annotations, with four cutoffs. At fuel 1,000 it matched 64 with two cutoffs on the examples annotated `*`.

The framework baseline had 145 passes, four skips and three health-check failures. The benchmark is missing 66 team Rev0 experiment records. The seeded incremental static suite had 194 passes and 35 failures. Both before/after runs produced the same failing test IDs. Running the framework and dynamic suites together on the completed implementation gave 258 passes, four skips and the same three health-check failures. The starter static suite had five passes and three skips. The team tree's pre-existing conflict markers in `.gitignore` remain a separate cleanup item.

## Team integration and attribution

Vaibhav can inspect both graphs and the four full logical IDs in the pagination report. Peter can use the Listing 1 and null-array captures to agree the summary-consumption and entry-domain contracts before implementing incremental static propagation. Magni can load either checksummed campaign map in a trace report with `decode_records(json.dumps(report["campaigns"]))`. Vignesh can supply the official edit manifest and enlarged-program generator to apply the same comparison to the planned benchmark. The 100 official edits, enlarged-program measurements, tool comparisons and final contribution allocation are outstanding. [Pagination graphs and decision records](../../reports/independent/pagination.json)

Codex implemented the integration, wrote and ran the additional tests, and generated this handoff. Gaurav's earlier executor, replay fixtures and tests are preserved in their own commit. Vaibhav authored the graph commits. This handoff records the assistance for review and the project's AI-use statement.
