variable "name" {
  description = "Prefix for every resource name."
  type        = string
  default     = "fgw-demo-mobility-lab"
}

variable "region" {
  description = "AWS region."
  type        = string
}

variable "vpc_id" {
  description = "Existing VPC. This example does not create a network."
  type        = string
}

variable "private_subnet_ids" {
  description = "Private subnets for the tasks and the load balancer. At least two."
  type        = list(string)

  validation {
    condition     = length(var.private_subnet_ids) >= 2
    error_message = "Give at least two private subnets in different availability zones."
  }
}

variable "client_cidr_blocks" {
  description = "Networks allowed to reach the internal load balancer."
  type        = list(string)
}

variable "certificate_arn" {
  description = "ACM certificate for the load balancer's HTTPS listener."
  type        = string
}

variable "api_host_names" {
  description = "Host names that clients use to reach the API, for example the name on the certificate. The MCP endpoint rejects requests for any other host. The load balancer's own DNS name is always added."
  type        = list(string)
  default     = []
}

variable "image_tag" {
  description = "Immutable image tag to deploy, for example a git commit id."
  type        = string
}

variable "database_url_secret_arn" {
  description = "Secrets Manager secret that holds the Postgres connection URL. The database is out of scope here."
  type        = string
}

variable "database_security_group_id" {
  description = "Security group of the Postgres instance. A rule is added that lets the tasks connect."
  type        = string
}

variable "api_desired_count" {
  description = "Number of API tasks."
  type        = number
  default     = 2
}

variable "worker_desired_count" {
  description = "Number of worker tasks. Workers lease jobs from the database, so several can run."
  type        = number
  default     = 1
}

variable "task_cpu" {
  description = "CPU units per API or worker task."
  type        = number
  default     = 512
}

variable "task_memory" {
  description = "Memory per API or worker task in MiB."
  type        = number
  default     = 1024
}

variable "batch_task_cpu" {
  description = "CPU units for the scheduled batch task."
  type        = number
  default     = 1024
}

variable "batch_task_memory" {
  description = "Memory for the scheduled batch task in MiB."
  type        = number
  default     = 2048
}

variable "batch_schedule_expression" {
  description = "EventBridge schedule for the batch run, as a cron or rate expression in UTC."
  type        = string
  default     = "cron(0 5 ? * MON *)"
}

variable "batch_schedule_enabled" {
  description = "Whether the schedule starts runs. The rule is created disabled unless this is true."
  type        = bool
  default     = false
}

variable "batch_timeout_seconds" {
  description = "The state machine stops a batch task that runs longer than this."
  type        = number
  default     = 1800
}

variable "artifact_noncurrent_days" {
  description = "Days to keep replaced versions of objects in the artifact bucket."
  type        = number
  default     = 365
}

variable "log_retention_days" {
  description = "CloudWatch log retention in days, for the task logs and the state machine log."
  type        = number
  default     = 30
}

variable "tags" {
  description = "Extra tags for every resource."
  type        = map(string)
  default     = {}
}
