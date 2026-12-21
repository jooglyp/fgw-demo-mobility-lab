# Reports

Copies of reports from local runs. Every case and every number is synthetic. A score describes this set of cases on one laptop and predicts nothing about a real system.

| File | What was run | Code version | Decision |
| --- | --- | --- | --- |
| `forecast-benchmark.md`, `.json` | The forecast models on four time-ordered folds of the 26-week history | `cc02662` | The full candidate is proposed; the hour-only candidate is not |
| `final-scoring.md`, `.json` | The promoted model and the baseline on the four sealed weeks. Written once | `a41a529` | None. It is a measurement |
| `dev-offline.md` | 57 development questions with the scripted test double | `8ba30fb` | GREEN against `baselines/dev-offline.json`, which was accepted from this run |
| `dev-local-model.md` | 77 development questions with the local model, model-written explanations | `a41a529` | AMBER: no hard stop failed, no accepted baseline exists for the local model |
| `dev-local-model-plain.md` | The same questions with plain reports in place of model-written explanations | `a41a529` | Not checked against a baseline |
| `holdout-local-model.md` | 48 held-out questions with the local model. Run once | `a41a529` | AMBER, for the same reason |

Notes for reading them:

- The development questions were used three times to change prompts and checks before the run recorded here (see `docs/decisions.md`, entry 10). Their score is therefore optimistic. The held-out questions were not run or read before the one run recorded here.
- In `dev-local-model-plain.md` the row "Model-written explanation passed the check and was shown" reads 0 of 50. In plain mode no model-written explanation is requested, so the row has no meaning there.
- "Reported numbers equal the independent reference" counts a question that was wrongly declined as not equal, because it has no numbers. Among the questions that were answered, every reported number equalled the reference in all four runs.
- The code version of a report is the commit the run was made on. The reports were added to the repository in a later commit.
- Three earlier local-model runs on the development questions were made on uncommitted code while the prompts changed. They are summarised in the decision log and are not kept here.
