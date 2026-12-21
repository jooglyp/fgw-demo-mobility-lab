# fgw-demo-mobility-lab. Every target runs offline on synthetic data unless it says otherwise.
SHELL := /bin/bash
# No -u here: when bash decides to read a system startup file (it does for some remote
# sessions), an unset PS1 in that file would stop every target.
.SHELLFLAGS := -eo pipefail -c
.DEFAULT_GOAL := help

# Keep uv in this repository's own environment even if the shell points it elsewhere.
# On WSL with the repository on a Windows drive, installing into .venv is very slow. Put the
# environment on the Linux side instead: make VENV=$$HOME/.venvs/fgw-demo-mobility-lab <target>
VENV ?= $(CURDIR)/.venv
export UV_PROJECT_ENVIRONMENT := $(VENV)

UV       ?= uv
DOCKER   ?= docker
TF       ?= terraform
GITLEAKS ?= gitleaks
RUN      := $(UV) run --frozen
EVAL     := $(RUN) python -m mobility_lab.evalkit
COMPOSE  := $(DOCKER) compose
RUNS     := var/runs
BASELINE := evals/baselines/dev-offline.json
REVIEWER ?=

.PHONY: help install demo serve test regression lint types format generate rubric rubric-check \
        eval eval-model eval-holdout release-check review model-bootstrap load-test \
        smoke infra-check licenses secrets-scan verify down clean

help: ## list the targets
	@grep -E '^[a-z-]+:.*##' $(MAKEFILE_LIST) | sed -E 's/:.*## /\t/' | sort | awk -F'\t' '{printf "  %-16s %s\n", $$1, $$2}'

# --inexact keeps the optional local-model packages once model-bootstrap has installed them.
install: ## install locked dependencies into .venv
	$(UV) sync --frozen --inexact

demo: install ## scripted walkthrough: questions, a batch run, refusals, approval, promotion, replay
	$(RUN) mobility-lab demo

serve: install ## API and lab screen on http://127.0.0.1:8080 (synthetic data)
	$(RUN) mobility-lab serve

test: install ## unit, integration and evaluation-kit tests
	$(RUN) pytest tests/unit tests/integration tests/evals

regression: install ## named regressions: restart mid-run, self-approval, replayed approval, stale model
	$(RUN) pytest tests/regression

lint: install ## formatting and lint checks
	$(RUN) ruff format --check .
	$(RUN) ruff check .

format: install ## rewrite files to the configured format
	$(RUN) ruff format .
	$(RUN) ruff check --fix .

types: install ## static type check
	$(RUN) pyright

generate: install ## rewrite the synthetic network, demand history and question cases from the seeded generator
	$(RUN) mobility-lab generate

rubric: install ## regenerate evals/RUBRIC.md and evals/checks.json from the failure-mode registry
	$(EVAL) rubric

rubric-check: install ## fail if generated files differ from their sources
	$(RUN) mobility-lab generate --check
	$(EVAL) rubric --check

eval: rubric-check ## offline evaluation on the development split against the accepted baseline
	$(EVAL) judge
	$(EVAL) run --profile offline --split dev --label dev-offline --out $(RUNS)
	$(EVAL) gate --run "$$(ls -d $(RUNS)/*-dev-offline | tail -1)" --baseline $(BASELINE)

model-bootstrap: ## download the pinned open model (about 1.1 GB) into var/models
	$(UV) sync --frozen --extra local-model
	$(RUN) --extra local-model mobility-lab model-bootstrap

eval-model: ## evaluation with the local language model; needs model-bootstrap first
	@test -f var/models/MODELS.json || { echo "var/models/MODELS.json is missing. Run 'make model-bootstrap' first."; exit 1; }
	$(RUN) --extra local-model python -m mobility_lab.evalkit run --profile local-model --split dev --label dev-local-model --out $(RUNS)
	$(RUN) --extra local-model python -m mobility_lab.evalkit gate --run "$$(ls -d $(RUNS)/*-dev-local-model | tail -1)" --baseline evals/baselines/dev-local-model.json

eval-holdout: ## run the held-out split once for a frozen candidate (local model)
	@test -f var/models/MODELS.json || { echo "var/models/MODELS.json is missing. Run 'make model-bootstrap' first."; exit 1; }
	$(RUN) --extra local-model python -m mobility_lab.evalkit run --profile local-model --split holdout --label holdout-local-model --out $(RUNS)

release-check: ## the development check plus the items only the owner can complete
	$(EVAL) gate --run "$$(ls -d $(RUNS)/*-dev-offline | tail -1)" --baseline $(BASELINE) --release

review: ## offline review view for the latest run; usage: make review REVIEWER=your-name
	@test -n "$(REVIEWER)" || { echo "Set REVIEWER, for example: make review REVIEWER=your-name"; exit 1; }
	$(EVAL) review --run "$$(ls -d $(RUNS)/* | tail -1)" --reviewer "$(REVIEWER)"

load-test: install ## repeatable local load test against an in-process service
	$(RUN) python scripts/load_test.py

smoke: ## build the image, start api, worker and Postgres, run one batch run and one question through, stop
	$(COMPOSE) up --build --detach --wait --wait-timeout 180
	$(RUN) python scripts/smoke.py http://127.0.0.1:8080 --docker "$(DOCKER)" || { $(COMPOSE) logs --tail 60; $(COMPOSE) down --volumes; exit 1; }
	$(COMPOSE) down --volumes

infra-check: ## format and validate the Terraform example; never plans or applies
	$(TF) -chdir=infra/aws fmt -check -recursive
	$(TF) -chdir=infra/aws init -backend=false -input=false -lockfile=readonly
	$(TF) -chdir=infra/aws validate

licenses: install ## fail if a runtime dependency has a licence outside the allowed list
	$(RUN) python scripts/check_licenses.py

secrets-scan: ## scan the working tree and the history for secrets (needs gitleaks)
	$(GITLEAKS) dir . --redact --no-banner
	$(GITLEAKS) git . --redact --no-banner

verify: lint types test regression eval licenses smoke infra-check ## every check; stops at the first failure
	@echo "verify: all checks passed"

down: ## stop the compose stack and remove its volumes
	$(COMPOSE) down --volumes --remove-orphans

clean: ## remove local run outputs, traces and the demo database (keeps downloaded models)
	$(RUN) python scripts/clean.py
