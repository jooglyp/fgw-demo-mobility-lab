# Infrastructure example

Status: **scaffolded and validated**. The Terraform under `infra/aws` passes `terraform fmt -check`, `terraform init -backend=false` and `terraform validate`. It has never been planned or applied. No state file, account id or credential exists for it, and nothing in this repository runs in a cloud account.

```bash
make infra-check    # format check, init without a backend, validate
```

## What the AWS example describes

| Resource | File | Notes |
| --- | --- | --- |
| ECR repository | `main.tf` | Immutable tags, scan on push, keeps the last 20 images |
| ECS cluster, two services | `main.tf` | Fargate. API and batch worker from one image. Non-root user, read-only root file system, all Linux capabilities dropped, container health checks, 30 second stop timeout |
| Deployment safety | `main.tf` | 100 percent minimum healthy, circuit breaker with rollback |
| Batch task definition | `batch.tf` | The same image with the command `mobility-lab batch --candidate full`. Runs once and exits. No service keeps it alive |
| Step Functions state machine | `batch.tf` | One state: run the batch task with `ecs:runTask.sync`, wait for it, end. A non-zero exit fails the execution. No retry |
| EventBridge schedule rule | `batch.tf` | Starts the state machine on a cron expression. Created disabled unless `batch_schedule_enabled` is true |
| S3 bucket | `storage.tf` | For model artifacts and experiment records. Versioning on, public access blocked, encrypted at rest, requests without TLS denied, replaced versions expire after a set number of days |
| Internal load balancer | `network.tf` | HTTPS listener, target health on `/readyz` |
| Security groups | `network.tf` | Load balancer to API on 8080; tasks to Postgres on 5432; HTTPS out for image pulls, logs and secrets |
| IAM roles | `iam.tf` | Five roles, listed below |
| Log groups | `main.tf`, `batch.tf` | One per service, one for the batch task, one for the state machine. Retention set by a variable |

The IAM roles:

| Role | Used by | May do |
| --- | --- | --- |
| Execution | ECS, to start any task | Pull this image, write these log groups, read one secret |
| Task | The API | Nothing. The API calls no AWS API |
| Pipeline | The worker and the batch task | `s3:PutObject` under `models/` and `experiments/` in the artifact bucket. No read, list or delete |
| State machine | Step Functions | Run this one task definition on this cluster, describe and stop tasks on this cluster, pass the execution and pipeline roles to ECS, manage the rule that reports task completion, deliver its own logs |
| Schedule | EventBridge | Start this one state machine |

Inputs are in `variables.tf`. `example.tfvars` shows their shape with placeholder identifiers that do not exist.

## How the two paths map

The interactive path is the API service behind the load balancer. A question is answered inside one request.

The batch path has three parts:

1. On the schedule, the state machine runs the batch task. The task ingests the demand history, builds features, trains, evaluates and decides. It exits 0 when the run waits for a person, or when it has nothing new to propose. It works pipeline steps only and never promotes a model: promotion jobs are left to the worker service.
2. A person reads the benchmark on the lab screen and approves or rejects through the API. The person who approves must not be the one who started the run. A scheduled run is started as the demo operator identity, so any approver other than that identity can decide.
3. The worker service carries out the approval and promotes the model. It runs all the time because an approval expires after 15 minutes by default.

Both paths read and write the same Postgres database.

## What it leaves out

- **Network.** It expects an existing VPC and private subnets.
- **Database.** It expects an existing Postgres instance, its security group and a Secrets Manager secret holding the connection URL.
- **Certificate and sign-in.** It expects an ACM certificate. The demo has no sign-in: it trusts a request header that names a demo user. A real deployment needs sign-in in front of the lab screen, the API and the MCP endpoint.
- **Writing to the bucket.** This part is design only. The application does not call S3. Today the pipeline keeps model artifacts and the experiment record in Postgres and writes a copy of the record to the directory named by `MOBILITY_LAB_EXPERIMENT_DIR`, which is `/tmp` in these task definitions and is lost when the task stops. An export step that copies both to the bucket has not been written. The pipeline role already carries the one permission that step would need.
- **Remote state and a deployment pipeline.** There is no backend block and no job that plans or applies. The next section says what a pipeline would look like.
- **Language model.** The image carries the offline profile, where a scripted test double stands in for the model. A hosted or self-hosted model endpoint would be configured through the model adapter settings.
- **Alarms.** Nothing notifies a person when a scheduled execution fails or when a run waits for approval.

## Delivery, sign-in and storage (design only)

None of this was built or run.

- **Delivery.** A pull request runs the CI workflow in this repository, which needs no credentials. On merge, a build job would assume an AWS role through GitHub's OIDC provider, with the role's trust policy limited to this repository and the main branch, and push an image tagged with the commit id. No long-lived key is stored in GitHub. A person approves the deployment in a protected environment, and only then a job plans and applies with the new image tag. This needs remote state with locking and separate roles for plan and apply.
- **Sign-in.** OIDC sign-in at the load balancer, with the user and groups passed to the API as verified claims. The reviewer named in a promotion approval would come from that claim in place of the demo header.
- **Storage by purpose.** Postgres holds what must be consistent with a promotion: runs, step outputs, approvals, the model in service and the audit trail. Model artifacts and experiment records would go to the versioned S3 bucket in the example, written by the batch task's role. A key-value table such as DynamoDB was considered for short-lived state and left out, because the only such state is the job lease, and it must change in one transaction with the run. No vector index is needed, because nothing is retrieved by similarity.

## Deploy, roll back and tear down

These steps are written for a reader who wants to try the example in their own account. They were not run for this repository. Applying creates resources that cost money.

Prerequisites: an AWS account and credentials outside this repository, a VPC with two private subnets that can reach ECR, CloudWatch Logs and Secrets Manager, a Postgres instance with its security group, a secret holding `postgresql+psycopg://...`, and an ACM certificate.

```bash
cd infra/aws
cp example.tfvars my.tfvars            # replace every placeholder; my.tfvars is not committed
terraform init                         # add a backend block first if state should be remote

# 1. Registry first, so there is somewhere to push the image.
terraform apply -var-file=my.tfvars -target=aws_ecr_repository.app
docker build -t <repository_url>:<commit-id> ../..
docker push <repository_url>:<commit-id>

# 2. Everything else, from a saved plan.
terraform plan -var-file=my.tfvars -var image_tag=<commit-id> -out=change.tfplan
#    Manual approval boundary: a person reads the plan before it is applied.
terraform apply change.tfplan

# 3. One batch run by hand, before the schedule is switched on.
aws stepfunctions start-execution --state-machine-arn <batch_state_machine_arn>
```

Switch the schedule on by applying again with `batch_schedule_enabled = true`.

Roll back: apply again with the previous commit id as `image_tag`. Tags are immutable and the registry keeps the last 20 images. A deployment whose tasks fail their health checks is stopped by the circuit breaker without anyone acting. Rolling back the image does not change which forecast model is promoted. That is a row in the database, and it changes only through an approved batch run.

Tear down: `terraform destroy -var-file=my.tfvars`. The ECR repository and the artifact bucket, including every object version in it, must be emptied first. The database, the secret, the certificate and the network were not created here and are not removed.

Cost drivers, without amounts: three always-on Fargate tasks at the default counts, the load balancer, NAT or VPC endpoints for outbound HTTPS, log ingestion, one short Fargate task for each scheduled run, object storage in the bucket, and the database that is out of scope here. State machine executions and schedule rules are a small part.

## The same design on other clouds

This mapping is **design only**. Nothing here was built or run on Azure or Google Cloud.

| Concern | AWS (this example) | Azure | Google Cloud |
| --- | --- | --- | --- |
| Image registry | ECR | Container Registry | Artifact Registry |
| Run the API without managing servers | ECS on Fargate | Container Apps | Cloud Run |
| Run the worker loop | ECS service on Fargate | Container Apps with a minimum of one replica | Cloud Run worker pools or GKE Autopilot |
| Run one batch task to completion | ECS task on Fargate | Container Apps jobs | Cloud Run jobs |
| Schedule for the batch run | EventBridge schedule rule | Logic Apps recurrence trigger, or the cron trigger of a Container Apps job | Cloud Scheduler |
| Workflow that starts the task and waits for it | Step Functions | Logic Apps or Durable Functions | Workflows |
| Model artifacts and experiment records | S3 bucket with versioning | Blob Storage container with versioning | Cloud Storage bucket with object versioning |
| HTTPS entry point | Application Load Balancer, internal | Application Gateway or Container Apps ingress | Internal Application Load Balancer |
| Postgres | RDS for PostgreSQL | Azure Database for PostgreSQL flexible server | Cloud SQL for PostgreSQL |
| Secret for the database URL | Secrets Manager | Key Vault | Secret Manager |
| Identity of the running container | Task role and execution role | Managed identity | Service account |
| Logs | CloudWatch Logs | Log Analytics | Cloud Logging |
| Traces | X-Ray through an OpenTelemetry collector | Application Insights through an OpenTelemetry collector | Cloud Trace through an OpenTelemetry collector |
| Health-based rollout | ECS deployment circuit breaker | Container Apps revisions with traffic split | Cloud Run revisions with traffic split |

Three parts of the application need care on any platform:

1. **The worker is a polling loop, not a request handler.** Platforms that scale to zero on HTTP traffic will stop it. It needs an always-on instance, or the job hand-off needs to become a push from a queue.
2. **The MCP endpoint rejects unknown host names.** `MOBILITY_LAB_MCP_ALLOWED_HOSTS` must contain the host name clients use to reach the API. The example fills it from `api_host_names` and the load balancer's DNS name.
3. **The batch task and the worker read the same job queue.** `mobility-lab batch` queues its run, works through the queue, and then waits until the run rests (awaiting approval, no change, or failed) or its timeout passes. Either process may take the job; the run is recorded once because a job is claimed with a lease. The batch command exits non-zero only when the run fails or the timeout passes.
