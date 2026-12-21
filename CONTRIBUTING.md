# Contributing

This is a demonstration project. Issues and pull requests are welcome, and replies may be slow.

## Ground rules

1. **Synthetic data only.** Every fixture, case, label and example in this repository is invented. The operator, the routes, the stops, the people and the boarding counts do not exist. Do not add real ridership data, real schedules, real names, real organisations or data derived from them. New fixtures come from the seeded generator in `src/mobility_lab/synth`, and `fixtures/MANIFEST.json` records their hashes.
2. **No secrets.** Do not commit keys, tokens, `.env` files, state files, traces or run outputs. `make secrets-scan` checks the tree and the history.
3. **State what was run.** A pull request should say which `make` targets were run and what they printed. If a check was skipped, say so.
4. **Dependencies and models need a licence.** Add new ones to `docs/provenance.md` with their source and licence. `make licenses` must pass.

## Setup

```bash
make install      # locked dependencies into .venv
make demo         # scripted walkthrough
make verify       # every check; needs Docker and Terraform
```

Without Docker or Terraform, run the parts: `make lint types test regression eval licenses`.

## Changing behaviour

- **A bug in the question path or the batch path.** Add a failing test under `tests/regression` first, then fix it.
- **A prompt, the router or explanation contract, or a language model.** Run `make eval` (and `make eval-model` if it affects the local model profile) and include the comparison with the accepted baseline. Changes are chosen on the development split. The held-out split is run once for a candidate that is otherwise finished.
- **The forecast model or its features.** The batch pipeline compares a candidate with the seasonal-naive baseline on time-ordered folds and proposes the winner. Include the benchmark table from a batch run. `fixtures/future_window.csv` is the four weeks after the history. It is read once, for final scoring of a frozen candidate, and never to choose between candidates.
- **A new way to fail.** Add it to `evals/failure_modes.yaml`, run `make rubric`, and add cases or checks for it.
- **A new tool.** Add it to the registry in `src/mobility_lab/tools.py` with a typed argument model, the roles that may call it and whether it is read-only. Decide first what code can compute, and give the model a draft type with no field for those things. A read-only analyst tool also appears on the MCP endpoint, so update `EXPOSED` in `src/mobility_lab/mcp_server.py` and the tool list in `scripts/smoke.py`. Add regression tests for its declines and its argument checks.
- **Approval or promotion rules.** Add a regression test for the refusal first: self-approval, a missing role, another artifact version, an expired or replayed approval.
- **A threshold in `evals/gates.yaml`.** Explain the new number in the file's `why` field.
- **Fixtures.** Edit the generator, run `make generate`, and commit the generator and its output together. `make rubric-check` fails if they differ.
- **The container, the compose stack or the Terraform example.** Run `make smoke` and `make infra-check`. The Terraform under `infra/aws` is validated and never applied. Do not add state, account ids or credentials.

## Baselines

`python -m mobility_lab.evalkit baseline-accept` writes a baseline with the name of the person who accepted it. Accept a baseline only after reading the run's report and its list of failures. The release check requires the repository owner's name on the baseline.

## Style

- Python 3.12, formatted and linted with Ruff, type checked with Pyright (`make lint types`).
- Documentation uses plain sentences. Say what was measured and how. Mark each capability as implemented and tested, scaffolded and validated, or design only.
