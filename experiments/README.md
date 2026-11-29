# Evaluation

```sh
uv sync
uv run jpamb build
uv run python experiments/run_all.py --spotbugs path/to/spotbugs.jar --infer path/to/infer
```

`run_all.py` runs the tests, the three invalidation modes on the 100 edits and
on the larger program, the statistics and the tool comparison. It writes to
`results/`:

| File | Content |
|---|---|
| `results.txt` | The numbers the paper reports |
| `edits.jsonl`, `larger.jsonl` | One line per edit and repetition |
| `summary.json`, `larger-summary.json` | RQ1 counts, RQ2 totals and Wilcoxon tests, RQ3 per edit rule |
| `table.tex`, `larger-table.tex` | The RQ3 tables |
| `tools.json` | Introduced bugs that SpotBugs and Infer report |

| Script | What it does |
|---|---|
| `revisions.py` | Writes the 100 edits into `Incremental.java` (`mRev1`, `mRev2`, ... per method, with a copy of each caller), and `edits.json` |
| `run_edits.py` | Runs full, call-graph and behaviour-based invalidation on each edit |
| `larger.py` | The larger program: copies of the 20 methods with shifted constants |
| `stats.py` | RQ1 counts, RQ2 Wilcoxon signed-rank tests, RQ3 table per edit rule |
| `tools.py` | Runs SpotBugs and Infer on the revisions |

## Edit rules

`revisions.py` marks an edit as a `refactor` when it cannot change what the
method does: `x <= 50` to `x < 51`, or `x % 4 == 0` to `x % -4 == 0`. Every
other edit changes a constant, a comparison or an operator. `stats.py` splits
those by whether the summary of the edited method changed, which gives the
three rules: restructure, same summary, change summary.

After changing the Rev0 methods, run `revisions.py` and `jpamb build` again.
