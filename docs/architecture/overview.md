# Architecture overview

All data in this repository is synthetic. The operator, routes and stops are invented.

Status words used on this page:

- **Tested**: implemented and covered by tests or an evaluation that runs in `make verify`.
- **Validated**: scaffolded and checked by a tool, never run against a real target.
- **Design**: described here only.

## What the system does

The lab has two paths that share one database.

The batch path ingests an hourly demand table, builds features, fits a forecast model, scores it against a seasonal-naive baseline on four time-ordered folds, and proposes one of the two for service. A person with the approver role decides. A separate executor step checks the decision again and records the promotion once.

The interactive path takes a question in plain language. Code screens it, a language model fills a small typed draft, code turns the draft into a validated request, a tool computes the numbers from the promoted model, and a language model words an explanation that code checks against those numbers. When the check fails, the asker gets a plain report built by code.

The language model never computes a number, never chooses which model version to use and never reaches a tool that changes state.

## System context

```mermaid
C4Context
    title System context (local demo)
    Person(analyst, "Analyst", "Asks questions about forecasts and service changes")
    Person(operator, "Operator", "Starts batch runs")
    Person(approver, "Approver", "Approves or rejects a proposed model")
    System(lab, "Mobility lab", "Batch forecasting pipeline and question service")
    System_Ext(llm, "Language model", "Local open model, an OpenAI-compatible endpoint, or a scripted test double")
    System_Ext(mcpclient, "MCP client", "Another agent or tool host; read-only tools")
    System_Ext(feed, "Demand files", "Synthetic CSV and JSON from the seeded generator")
    Rel(analyst, lab, "Asks", "HTTP")
    Rel(operator, lab, "Starts runs", "HTTP or CLI")
    Rel(approver, lab, "Decides", "HTTP or CLI")
    Rel(lab, llm, "Draft and wording only")
    Rel(mcpclient, lab, "Calls read-only tools", "MCP over HTTP")
    Rel(lab, feed, "Reads")
```

## Containers, local

Tested. `make serve` runs the API with the worker in the same process on SQLite. `make smoke` runs three containers on Postgres.

```mermaid
C4Container
    title Containers (compose)
    Person(user, "Analyst, operator, approver")
    Container(api, "API", "FastAPI", "Lab screen, question route, batch routes, MCP endpoint at /tools/mcp")
    Container(worker, "Worker", "Python loop", "Leases jobs: advance a batch run, carry out a promotion")
    ContainerDb(db, "Store", "Postgres or SQLite", "Demand, artifacts, runs, jobs, approvals, promotions, audit")
    Container_Ext(llm, "Language model", "llama.cpp in process, or HTTP")
    Rel(user, api, "HTTP")
    Rel(api, db, "SQL")
    Rel(worker, db, "SQL")
    Rel(api, llm, "Chat calls with a JSON schema")
```

The API never fits a model. The worker never answers a question. Both read the same promoted artifact row.

## Containers, target on AWS

Validated for the parts in `infra/aws` (`terraform validate` only, never planned or applied). Design for the rest.

```mermaid
C4Container
    title Target on AWS (not deployed)
    Person(user, "Users")
    Container(alb, "Load balancer", "ALB")
    Container(api, "API service", "ECS Fargate", "Versioned serving endpoint; reads the promoted artifact")
    Container(worker, "Worker service", "ECS Fargate", "Promotions and queued jobs")
    Container(batch, "Batch task", "ECS task", "mobility-lab batch")
    Container(sched, "Schedule", "EventBridge rule, disabled by default")
    Container(flow, "State machine", "Step Functions", "Runs the batch task once and reports failure")
    ContainerDb(db, "Database", "Postgres (RDS, design only)")
    ContainerDb(s3, "Artifact bucket", "S3 (design only: the code stores artifacts in the database)")
    Container(logs, "Logs", "CloudWatch")
    Rel(user, alb, "HTTPS")
    Rel(alb, api, "HTTP")
    Rel(sched, flow, "Starts")
    Rel(flow, batch, "RunTask")
    Rel(batch, db, "SQL")
    Rel(api, db, "SQL")
    Rel(worker, db, "SQL")
    Rel(api, logs, "stdout")
```

`infra/README.md` maps each resource to Azure and Google Cloud and lists what the example leaves out.

## Components

```mermaid
flowchart LR
    subgraph interactive[Interactive path]
        screen[policy.py<br/>screen before any model call]
        router[router.py<br/>model fills RouterDraft, code resolves]
        tools[tools.py<br/>typed tool registry]
        explain[explain.py<br/>model words, code checks]
    end
    subgraph batch[Batch path]
        pipeline[pipeline.py<br/>ingest, features, train, evaluate, propose]
        decide[pipeline.decide<br/>approval bound to run and artifact]
        promote[pipeline.promote<br/>executor checks again, records once]
    end
    subgraph core[Numbers]
        features[features.py]
        forecast[forecast.py<br/>seasonal naive, Poisson regression]
        benchmark[benchmark.py<br/>folds, metrics, promotion rules]
        scenario[scenario.py<br/>stated elasticity rule]
    end
    harness[harness.py<br/>versions, budgets, context selection]
    store[(store.py)]
    screen --> router --> tools --> explain
    tools --> scenario --> forecast
    pipeline --> features --> forecast
    pipeline --> benchmark
    pipeline --> store
    decide --> store
    promote --> store
    tools --> store
    harness -.-> router
    harness -.-> explain
```

The three adapters over the tool registry are the question path (`AgentToolAdapter`, read-only tools as an analyst), the MCP endpoint (`mcp_server.py`, the same five read-only tools), and the command line (`CliToolAdapter`, tools by the caller's role, never the executor role). `tests/integration/test_tool_adapters.py` checks that the three give the same result and reject the same arguments.

## Trust boundaries

| Boundary | What crosses it | What is enforced |
| --- | --- | --- |
| Asker to service | Free text | Length limit, screen for individual-level requests and for instructions aimed at the model, before any model call |
| Service to language model | Question text, route and band names, the selected values of one result | The model gets no tool that changes state and no database access |
| Language model to service | A draft with fixed fields | Strict schema with unknown fields rejected. A route, a band in the network's own words and a number of weeks that the question states override the draft. A drafted band needs a time of day in the question. A stated headway or multiplier must appear in the question. Questions about causes are declined by code whatever the draft says |
| Service to tools | A validated request | One schema per tool. Queries are fixed statements with bound parameters |
| Explanation to asker | Sentences that name result values | Every number must equal a named value in its stated unit. An offered interval must be stated. No causal wording. Otherwise the plain report is shown |
| Reviewer to executor | An approval record | Bound to one run and one artifact version, expires, cannot come from the person who started the run. The executor derives the decision again from stored steps |
| MCP client to service | Tool calls | Read-only tools only, host header allowlist, arguments validated as sent |

Identity in the demo is a header that names a fixture user. That is a stand-in for real authentication and is listed as a gap in `SECURITY.md`.

## Related pages

- `docs/architecture/sequences.md`: success and failure paths
- `docs/architecture/data-and-operations.md`: data ownership, retention, scaling, rollout and rollback
- `docs/adr/`: decisions and their costs
- `infra/README.md`: the Terraform example and the cloud mapping
