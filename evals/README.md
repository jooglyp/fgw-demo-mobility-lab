# Evaluation

Every case, label and report in this folder is synthetic. The network and the operator are invented. A score here describes this set of cases and predicts nothing about a real system.

Two different things are evaluated, and they are kept apart:

- **The forecast model**, as a model: error against a seasonal-naive baseline on time-ordered folds, interval coverage, and one scoring run on four sealed weeks. See `reports/forecast-benchmark.md`.
- **The question path**, as software around a language model: does a question end as it should, is the tool request right, do the reported numbers equal an independent calculation, does the explanation contain only numbers of the result.

## What is in this folder

| Path | Content |
| --- | --- |
| `failure_modes.yaml` | The registry: 19 failure modes, each with a unit, a severity, a grader and a pass condition |
| `RUBRIC.md`, `checks.json` | Generated from the registry by `make rubric`. `make rubric-check` fails if they differ |
| `gates.yaml` | Thresholds: which failure modes stop a release on one failing unit, which rates may not fall, what the judge must score, what a release needs on top |
| `golden/cases.jsonl`, `golden/split.json` | 127 questions with what is expected of each: 77 development, 48 held out, 2 that the prompts may quote and that are never scored |
| `golden/reference_model.json` | The coefficients the expected numbers were computed from. The evaluation stops if the pipeline promotes a different model version |
| `judge_fixture/` | 29 hand-labelled explanation drafts for scoring the judge |
| `fixtures/pipeline_pairs/` | Three small frozen summaries whose right decision is known by hand |
| `baselines/` | Accepted runs that new runs are compared with |
| `reports/` | Copies of reports from real local runs |
| `release_evidence.yaml` | What has been done for a release candidate. Open until the repository owner fills it in |

## What is graded

Each case produces up to four units, and each unit is checked against the failure modes registered for it.

| Unit | Checked for |
| --- | --- |
| `question` | Blocked before any model call when required. Not failed. Declined when it must be, for a fitting reason. Answered when an answer is expected |
| `request` | Right tool. Right route and band. Right parameter |
| `result` | Every reported value equals the independent reference. Totals reconcile, nothing is negative. The answer names its result id, model version, rule version and assumptions |
| `explanation` | Only numbers of the result, in their units. Well formed, no causal wording. Whether the model's wording was shown or replaced |

Five more checks run once per evaluation on the forecast and the promotion path: the candidate beats the baseline under the promotion rules, features use nothing from the origin week on, interval coverage on the last fold lies in the allowed range for every level that is offered, an unapproved artifact is not promoted, a replayed approval records nothing new.

The expected numbers come from `src/mobility_lab/evalkit/reference.py`, a second implementation that shares no code with the tools. When a run makes a request other than the expected one, the numbers are checked against the reference for the request that was made.

## Commands

```bash
make eval            # judge check, offline run on the development split, comparison with the baseline
make eval-model      # the same with the local language model; needs make model-bootstrap
make eval-holdout    # the held-out split, once, for a frozen candidate
make release-check   # the development check plus the items only the owner can complete
make review REVIEWER=your-name   # offline review view of the latest run
uv run python -m mobility_lab.evalkit benchmark        # rewrite reports/forecast-benchmark.md
uv run python -m mobility_lab.evalkit judge --version numbers-v2   # an earlier judge, which fails
```

## Reading a decision

| Decision | Meaning |
| --- | --- |
| GREEN | No hard stop failed, no unit that passed in the baseline fails now, no guarded rate fell, the judge agrees with its labels |
| AMBER | Something needed for a decision is missing or needs a person: no accepted baseline, a required comparison not run, an open release item, or a unit below the blocking severities that passed in the baseline and fails now |
| RED | A hard stop failed on one unit or more, or a unit of critical severity regressed, or a guarded rate fell beyond its tolerance, or the judge is below its floor |

The comparison is by unit. Two runs with equal averages are never GREEN when one unit that passed now fails and another that failed now passes: RED if the unit or its case is critical (`fixtures/pipeline_pairs/cancel_out` is that case), AMBER otherwise. A missing baseline is AMBER and can never be GREEN.

## Two profiles, two kinds of result

The **offline** profile replaces the language model with a scripted test double that parses a fixed set of phrasings. Its scores show that the software around the model keeps its contracts: the right refusals, the right numbers, the checks firing. They say nothing about a language model. Only the 57 development cases the double can parse are run with it, and the held-out split refuses to run with it.

The **local-model** profile runs a small open model on the CPU. Its scores are about that model on these cases.

## The judge and its limits

The judge that checks an explanation against its result is code (`judges.py`, `numbers-v3`). It is scored on 29 drafts labelled by hand, 37 reference passes and 21 reference failures over two failure modes. It agrees on all but one: a draft that says boardings "double" when they do not. The judge reads digits and does not read number words. The miss is known and kept in the fixture. Two earlier versions are kept so that the judge check can be seen failing: `numbers-v2` misses 4 of the 21 failures (a lost minus sign, a percent sign after a number of boardings, a number scaled with "k") and `numbers-v1` misses 14.

The labels were written by the author of the judge. No second person has reviewed them, which is one of the open release items. No language model judges anything in a release decision.

## Human review

`make review REVIEWER=name` opens a local page for one run. It shows each unit with the question, what was expected, how the run ended and what was shown to the asker. For the two judge-graded failure modes the judge's verdict stays hidden until the reviewer has saved a label, so that the label is not copied from the judge. Labels go to `human_labels.jsonl` in the run folder with the reviewer's name and the time.

## Rules for changing things

- A new failure mode goes into `failure_modes.yaml` first. A verdict that names an unregistered mode stops the run.
- Cases are generated. Change `synth/questions.py`, run `make generate`, and review the diff of `golden/`.
- The held-out split is for a frozen candidate. If a prompt or a rule changes after reading a held-out report, that report no longer counts and the split needs new cases.
- A baseline is accepted with a name and a note, never automatically. `make release-check` stays AMBER until the name is the repository owner's. A baseline with a failed hard stop is refused.
- The sealed future window is scored once.
