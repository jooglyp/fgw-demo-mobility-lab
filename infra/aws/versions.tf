# Example only. This configuration is formatted and validated in CI. It has never been
# planned or applied, and no state exists for it.
terraform {
  required_version = ">= 1.9"

  required_providers {
    aws = {
      source  = "hashicorp/aws"
      version = ">= 5.60, < 7.0"
    }
  }
}

provider "aws" {
  region = var.region

  default_tags {
    tags = merge(var.tags, { project = var.name, data_class = "synthetic" })
  }
}
