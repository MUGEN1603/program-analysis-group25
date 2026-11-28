# Evaluation

Scripts for RQ1-RQ3 and the tool comparison. They use the team's
`campaign_experiment.compare` and need the same environment as
`solutions/dynamic/reproduce.py`:

```sh
export PYTHONPATH="src:solutions/dynamic/src:solutions/incremental/src:experiments"
export PYTHONHASHSEED=1
```

| Script | What it does |
|---|---|
| `edits.py` | The 100 edits: one changed instruction each, 2-6 per team method |
| `larger.py` | The larger program: copies of the 20 methods with shifted constants |
| `run_edits.py` | Runs full, call-graph and behaviour-based invalidation per edit |
| `stats.py` | RQ1 counts, RQ2 Wilcoxon signed-rank tests, RQ3 table per edit rule |
| `classfile.py` | Writes an edit into a compiled `.class` file |
| `tools.py` | Runs SpotBugs on every edited class |

## Reproduce

```sh
python experiments/run_edits.py --repetitions 5                       # results/edits.jsonl
python experiments/stats.py                                          # results/summary.json, table.tex
python experiments/run_edits.py --copies 9 --first --repetitions 3 \
    --output results/larger.jsonl
python experiments/stats.py results/larger.jsonl
javac -g -d build/classes -sourcepath cases cases/jpamb/cases/Incremental.java
python experiments/tools.py --classes build/classes --spotbugs path/to/spotbugs.jar
```

## Edit rules

`edits.py` marks an edit as a `refactor` when it cannot change what the method
does: `x <= c` to `x < c + 1`, or `x % c` to `x % -c` before a test for zero.
Every other edit changes a constant, a comparison or an operator. `stats.py`
splits those by whether the static summary of the edited method changed, which
gives the proposal's three rules: restructure, same summary, change summary.

Edits are applied to the JVM2JSON bytecode, so no Docker image is needed.
