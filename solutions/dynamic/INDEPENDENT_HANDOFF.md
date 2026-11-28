# Coverage-guided fuzzing and revision replay

`dynamic-analysis` and the three-mode comparison driver use the same bounded
campaign runner. Each method has a deterministic input sequence for a given
seed and budget. A trial enters the mutation corpus when it reaches a new
instruction in the entry frame. Campaigns retain ordered trials and the first
witness for each observed error.

The comparison driver uses Vaibhav's revision diff and takes the transitive
caller closure across both call graphs. For an unchanged entry selected for
fuzzing, it replays affected direct calls on the trial's recorded operands in
both revisions. It compares the return or exception, instruction cost,
caller-visible array contents and aliases, and allocation counts. A changed
or inconclusive observation reruns the campaign. When the observations agree,
the new nested trace replaces the saved subtree for the next edit.

The bounded executor supports static methods over integers, booleans, void and
one-dimensional integer arrays. Unsupported bytecode and instruction cutoffs
are inconclusive. Campaign schema 3 includes the heap state needed to replay
within the caller's remaining allocation budget.

## Reproduce

Use Python 3.13 with the project test dependencies and a Java source launcher.
Run from the repository root.

```sh
export PYTHONPATH="$PWD/src:$PWD/solutions/dynamic/src:$PWD/solutions/incremental/src"
python -m pytest -q tests/test_revision.py solutions/dynamic/tests
python -m campaign_experiment pagination --all-team-entries --policy potential
python solutions/dynamic/reproduce.py --output /tmp/group25-results
```

The pagination edit changes the default page size from 10 to 11. The affected
set contains `pageSize`, `pageCount`, `itemsOnPage` and `lastPageItems`.
The reproduction script checks two fresh-process campaign files for byte
equality and writes the three-mode comparisons and replay decisions.
See [the nested replay tests](tests/test_call_replay.py) for a two-edit
check that saves and reloads the refreshed campaign.

Add `--team-store DIR` to a comparison to save validated campaign records in
the team's per-method store. Use the same directory, selected entries, policy
and configuration for the next edit. The driver reloads compatible campaigns
and rebuilds the old static-analysis state.

## Paper scope

Listing 1's `caller(1)` returns 2, raises division by zero, and returns 10
across the three revisions. The current static interpreter excludes division
by zero in Rev0 by using the argument constraint when interpreting the helper.
The standalone helper summary stays equal across Rev0 and Rev1, so that
equality alone cannot justify skipping the caller under the current
interpreter. The comparison uses a more conservative dependency check.

The local comparisons exercise engineering fixtures. The official edit set,
enlarged benchmark and tool comparisons are required for the paper's
evaluation. The original executor and fixtures are preserved in `2896d9a`.
Vaibhav authored the revision graph. Codex assisted with implementation,
testing and documentation.
