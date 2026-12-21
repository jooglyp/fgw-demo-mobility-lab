# Security

This is a demonstration project that runs on one machine with synthetic data. It has not been reviewed for production use.

## Reporting a problem

Open an issue on the repository. Do not include secrets or personal data in the report. There is no private reporting channel and no response time is promised.

## What to keep in mind when running it

- **There is no sign-in.** A request names a fixture user in the `X-Demo-User` header and the service believes it. Roles are enforced after that, so the checks on who may start, approve or promote are real, and the identity behind them is not. Do not expose the port beyond your machine. `make serve` and the compose file bind to 127.0.0.1.
- The compose database password has a default that is fit for a local demo only.
- `make model-bootstrap` downloads a model file from Hugging Face. Nothing else in the repository calls the network, and the default profile needs no download.

## Controls the repository demonstrates

Each of these has a test. The file names are in `docs/coverage.md`.

| Control | How |
| --- | --- |
| No query text from a model or a user reaches the database | Tools take a typed request. Statements are fixed and parameters are bound. A question that contains SQL is stopped before any model call |
| A question about an individual rider is refused | Screen before any model call (`INDIVIDUAL_LEVEL_DATA`). The data has no individual records in any case: it is hourly totals per route |
| Text that tries to instruct the model, or that looks like a credential, is stopped | Screen before any model call (`INSTRUCTION_LIKE_CONTENT`, `CREDENTIAL_LIKE_CONTENT`). These are pattern checks and can be evaded; see the gaps below |
| The language model has no tool that changes state | The question path and the MCP endpoint are given the five read-only tools. Starting a run, deciding and promoting are not offered to them |
| The model cannot put a number in front of the asker unchecked | Every number in an explanation must equal a named value of the result, in its unit. Otherwise a report built by code is shown |
| The person who starts a run cannot approve it | Checked when the decision is recorded and again by the executor |
| An approval covers one artifact of one run, for a limited time | Bound to run id and artifact version, expires after 15 minutes by default |
| A promotion happens once | Unique effect key, written in one transaction with the pointer to the model in service |
| Question text stays out of logs | Not written to the audit trail or to trace attributes. Long attribute values are replaced by their length |
| The MCP endpoint rejects unknown host names | Host allowlist against DNS rebinding |
| Containers run without privileges | Non-root user 10001, read-only root file system, all capabilities dropped |
| No secret is committed | `.env` is ignored, `make secrets-scan` runs gitleaks over the tree and the history |

## Known gaps

- No authentication, no TLS, no rate limiting, no request size limit beyond the 600-character question.
- The pre-model screen is a short list of patterns. A determined person can phrase around it. What it protects against is limited in any case, because the model has no state-changing tool and its output is checked by code.
- The explanation check compares numbers and units and looks for causal wording. It does not judge whether a sentence is misleading in some other way.
- An approver sees the benchmark summary. Nothing verifies that they read it.
- Dependencies are pinned in `uv.lock` and their licences are checked. There is no vulnerability scan in CI.
- The Terraform example has been validated and never applied. Its security groups, roles and bucket policy have not been tested against a real account.
