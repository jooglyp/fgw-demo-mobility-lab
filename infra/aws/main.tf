data "aws_caller_identity" "current" {}
data "aws_partition" "current" {}

locals {
  image = "${aws_ecr_repository.app.repository_url}:${var.image_tag}"

  # The same settings the compose file gives the processes. /tmp is the only writable path.
  common_environment = [
    { name = "MOBILITY_LAB_WORKER_MODE", value = "external" },
    { name = "MOBILITY_LAB_PROFILE", value = "offline" },
    { name = "MOBILITY_LAB_CLOCK", value = "system" },
    { name = "MOBILITY_LAB_HOST", value = "0.0.0.0" },
    { name = "MOBILITY_LAB_TRACE_DIR", value = "/tmp/traces" },
    { name = "MOBILITY_LAB_EXPERIMENT_DIR", value = "/tmp/experiments" },
  ]

  secrets = [
    { name = "MOBILITY_LAB_DATABASE_URL", valueFrom = var.database_url_secret_arn },
  ]

  # Long-running services. The scheduled batch task is defined in batch.tf.
  services = {
    api = {
      command = ["mobility-lab", "serve"]
      port    = 8080
      count   = var.api_desired_count
      role    = aws_iam_role.task.arn
      health  = ["CMD", "python", "-c", "import urllib.request;urllib.request.urlopen('http://127.0.0.1:8080/healthz', timeout=2)"]
      extra = [
        { name = "MOBILITY_LAB_PORT", value = "8080" },
        { name = "MOBILITY_LAB_MCP_ALLOWED_HOSTS", value = join(",", concat(var.api_host_names, [aws_lb.api.dns_name])) },
      ]
    }
    worker = {
      command = ["mobility-lab", "worker"]
      port    = null
      count   = var.worker_desired_count
      role    = aws_iam_role.pipeline.arn
      health  = ["CMD", "python", "-c", "import os,sys,time;sys.exit(0 if time.time()-os.path.getmtime('/tmp/worker.alive')<30 else 1)"]
      extra   = [{ name = "MOBILITY_LAB_WORKER_HEARTBEAT", value = "/tmp/worker.alive" }]
    }
  }

  log_groups = toset(concat(keys(local.services), ["batch"]))
}

# -- image registry -------------------------------------------------------------------
resource "aws_ecr_repository" "app" {
  name                 = var.name
  image_tag_mutability = "IMMUTABLE"

  image_scanning_configuration {
    scan_on_push = true
  }

  encryption_configuration {
    encryption_type = "AES256"
  }
}

resource "aws_ecr_lifecycle_policy" "app" {
  repository = aws_ecr_repository.app.name

  policy = jsonencode({
    rules = [{
      rulePriority = 1
      description  = "Keep the last 20 images so that a rollback target is always present."
      selection    = { tagStatus = "any", countType = "imageCountMoreThan", countNumber = 20 }
      action       = { type = "expire" }
    }]
  })
}

# -- logs -----------------------------------------------------------------------------
resource "aws_cloudwatch_log_group" "app" {
  for_each          = local.log_groups
  name              = "/ecs/${var.name}/${each.key}"
  retention_in_days = var.log_retention_days
}

# -- cluster --------------------------------------------------------------------------
resource "aws_ecs_cluster" "this" {
  name = var.name

  setting {
    name  = "containerInsights"
    value = "enabled"
  }
}

# -- tasks ----------------------------------------------------------------------------
resource "aws_ecs_task_definition" "app" {
  for_each                 = local.services
  family                   = "${var.name}-${each.key}"
  requires_compatibilities = ["FARGATE"]
  network_mode             = "awsvpc"
  cpu                      = var.task_cpu
  memory                   = var.task_memory
  execution_role_arn       = aws_iam_role.execution.arn
  task_role_arn            = each.value.role

  runtime_platform {
    operating_system_family = "LINUX"
    cpu_architecture        = "X86_64"
  }

  volume {
    name = "tmp"
  }

  container_definitions = jsonencode([{
    name                   = each.key
    image                  = local.image
    essential              = true
    command                = each.value.command
    user                   = "10001:10001"
    readonlyRootFilesystem = true
    stopTimeout            = 30
    environment            = concat(local.common_environment, each.value.extra)
    secrets                = local.secrets
    portMappings           = each.value.port == null ? [] : [{ containerPort = each.value.port, protocol = "tcp" }]
    mountPoints            = [{ sourceVolume = "tmp", containerPath = "/tmp", readOnly = false }]
    linuxParameters        = { capabilities = { drop = ["ALL"] }, initProcessEnabled = true }
    healthCheck = {
      command     = each.value.health
      interval    = 10
      timeout     = 3
      retries     = 5
      startPeriod = 20
    }
    logConfiguration = {
      logDriver = "awslogs"
      options = {
        "awslogs-group"         = aws_cloudwatch_log_group.app[each.key].name
        "awslogs-region"        = var.region
        "awslogs-stream-prefix" = each.key
      }
    }
  }])
}

# -- services -------------------------------------------------------------------------
resource "aws_ecs_service" "app" {
  for_each                           = local.services
  name                               = each.key
  cluster                            = aws_ecs_cluster.this.id
  task_definition                    = aws_ecs_task_definition.app[each.key].arn
  desired_count                      = each.value.count
  launch_type                        = "FARGATE"
  platform_version                   = "LATEST"
  deployment_minimum_healthy_percent = 100
  deployment_maximum_percent         = 200
  health_check_grace_period_seconds  = each.key == "api" ? 60 : null
  propagate_tags                     = "SERVICE"

  # A deployment that does not become healthy is stopped and the previous task set stays.
  deployment_circuit_breaker {
    enable   = true
    rollback = true
  }

  network_configuration {
    subnets          = var.private_subnet_ids
    security_groups  = [aws_security_group.tasks.id]
    assign_public_ip = false
  }

  dynamic "load_balancer" {
    for_each = each.key == "api" ? [1] : []

    content {
      target_group_arn = aws_lb_target_group.api.arn
      container_name   = "api"
      container_port   = 8080
    }
  }

  depends_on = [aws_lb_listener.https]
}
