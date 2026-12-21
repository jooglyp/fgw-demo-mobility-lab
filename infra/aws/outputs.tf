output "repository_url" {
  description = "Push the image here."
  value       = aws_ecr_repository.app.repository_url
}

output "api_dns_name" {
  description = "Internal DNS name of the load balancer."
  value       = aws_lb.api.dns_name
}

output "cluster_name" {
  description = "ECS cluster name."
  value       = aws_ecs_cluster.this.name
}

output "log_groups" {
  description = "CloudWatch log group per service and for the batch task."
  value       = { for key, group in aws_cloudwatch_log_group.app : key => group.name }
}

output "batch_state_machine_arn" {
  description = "State machine that runs one batch task. Start an execution by hand to run it outside the schedule."
  value       = aws_sfn_state_machine.batch.arn
}

output "batch_schedule_rule" {
  description = "EventBridge rule that starts the state machine."
  value       = aws_cloudwatch_event_rule.batch.name
}

output "artifact_bucket" {
  description = "Bucket for model artifacts and experiment records."
  value       = aws_s3_bucket.artifacts.bucket
}
