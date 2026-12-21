# Placeholder values that show the shape of the inputs. None of these identifiers exist.
region                     = "us-west-2"
vpc_id                     = "vpc-00000000000000000"
private_subnet_ids         = ["subnet-00000000000000001", "subnet-00000000000000002"]
client_cidr_blocks         = ["10.0.0.0/16"]
certificate_arn            = "arn:aws:acm:us-west-2:000000000000:certificate/00000000-0000-0000-0000-000000000000"
api_host_names             = ["lab.example.internal"]
image_tag                  = "replace-with-a-commit-id"
database_url_secret_arn    = "arn:aws:secretsmanager:us-west-2:000000000000:secret:replace-me"
database_security_group_id = "sg-00000000000000000"
batch_schedule_expression  = "cron(0 5 ? * MON *)"
batch_schedule_enabled     = false
