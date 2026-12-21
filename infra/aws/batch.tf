# The scheduled batch run: an EventBridge rule starts a Step Functions state machine, the
# state machine runs one ECS task and waits for it, and the execution ends.
#
# The task runs `mobility-lab batch --candidate full`. It ingests, builds features, trains,
# evaluates and decides, then exits 0 once the run waits for a person (or has nothing new to
# propose). It never promotes. A person approves through the API, and the worker service
# carries the approval out.

resource "aws_ecs_task_definition" "batch" {
  family                   = "${var.name}-batch"
  requires_compatibilities = ["FARGATE"]
  network_mode             = "awsvpc"
  cpu                      = var.batch_task_cpu
  memory                   = var.batch_task_memory
  execution_role_arn       = aws_iam_role.execution.arn
  task_role_arn            = aws_iam_role.pipeline.arn

  runtime_platform {
    operating_system_family = "LINUX"
    cpu_architecture        = "X86_64"
  }

  volume {
    name = "tmp"
  }

  # No health check: the task runs once and its exit code is the result.
  container_definitions = jsonencode([{
    name                   = "batch"
    image                  = local.image
    essential              = true
    command                = ["mobility-lab", "batch", "--candidate", "full"]
    user                   = "10001:10001"
    readonlyRootFilesystem = true
    stopTimeout            = 30
    environment            = local.common_environment
    secrets                = local.secrets
    mountPoints            = [{ sourceVolume = "tmp", containerPath = "/tmp", readOnly = false }]
    linuxParameters        = { capabilities = { drop = ["ALL"] }, initProcessEnabled = true }
    logConfiguration = {
      logDriver = "awslogs"
      options = {
        "awslogs-group"         = aws_cloudwatch_log_group.app["batch"].name
        "awslogs-region"        = var.region
        "awslogs-stream-prefix" = "batch"
      }
    }
  }])
}

# -- state machine --------------------------------------------------------------------
resource "aws_cloudwatch_log_group" "state_machine" {
  name              = "/aws/vendedlogs/states/${var.name}-batch"
  retention_in_days = var.log_retention_days
}

resource "aws_sfn_state_machine" "batch" {
  name     = "${var.name}-batch"
  role_arn = aws_iam_role.state_machine.arn
  type     = "STANDARD"

  # One state. A task that exits non-zero fails the execution. There is no retry: a failed
  # batch run is looked at by a person, not started again by the schedule.
  definition = jsonencode({
    Comment        = "Run one batch pipeline task and wait for it. Synthetic data."
    StartAt        = "RunBatch"
    TimeoutSeconds = var.batch_timeout_seconds
    States = {
      RunBatch = {
        Type     = "Task"
        Resource = "arn:${data.aws_partition.current.partition}:states:::ecs:runTask.sync"
        Parameters = {
          LaunchType      = "FARGATE"
          PlatformVersion = "LATEST"
          Cluster         = aws_ecs_cluster.this.arn
          TaskDefinition  = aws_ecs_task_definition.batch.arn
          NetworkConfiguration = {
            AwsvpcConfiguration = {
              Subnets        = var.private_subnet_ids
              SecurityGroups = [aws_security_group.tasks.id]
              AssignPublicIp = "DISABLED"
            }
          }
        }
        End = true
      }
    }
  })

  logging_configuration {
    log_destination        = "${aws_cloudwatch_log_group.state_machine.arn}:*"
    include_execution_data = false
    level                  = "ERROR"
  }

  depends_on = [aws_iam_role_policy.state_machine]
}

# -- schedule -------------------------------------------------------------------------
resource "aws_cloudwatch_event_rule" "batch" {
  name                = "${var.name}-batch"
  description         = "Starts the batch state machine on a schedule. Created disabled by default."
  schedule_expression = var.batch_schedule_expression
  state               = var.batch_schedule_enabled ? "ENABLED" : "DISABLED"
}

resource "aws_cloudwatch_event_target" "batch" {
  rule     = aws_cloudwatch_event_rule.batch.name
  arn      = aws_sfn_state_machine.batch.arn
  role_arn = aws_iam_role.schedule.arn
}
