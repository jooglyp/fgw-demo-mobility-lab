# Frozen comparison fixtures

Small hand-built evaluation summaries. They are synthetic and exist to test the comparison and decision code itself.

| Folder | What it shows | Expected decision |
| --- | --- | --- |
| `cancel_out/` | The candidate stops answering one question it had to decline and starts answering another one. The rate of correct declines is 1 of 2 on both sides. | RED |
| `improvement/` | The candidate fixes one failure and loses nothing. | GREEN |
| `bad_report/` | One unit fails FM-PRO-02 (a replayed approval recorded a second promotion). | RED |

Comparing a candidate with no baseline at all gives AMBER. A pair like `cancel_out` whose regressed unit is below the blocking severities gives AMBER too; `tests/evals/test_comparisons.py` builds that pair in code.
