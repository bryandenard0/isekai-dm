# The bot's home on AWS. See docs/runbook.md for how to apply it.

terraform {
  required_version = ">= 1.11"
  required_providers {
    aws = {
      source  = "hashicorp/aws"
      version = "~> 6.0"
    }
  }
  # The bucket and region are given at init (see the runbook): backend blocks can't read variables.
  backend "s3" {
    key          = "isekai-dm/terraform.tfstate"
    encrypt      = true
    use_lockfile = true
  }
}

provider "aws" {
  region = var.region
  default_tags {
    tags = { App = "isekai-dm", ManagedBy = "terraform" }
  }
}

data "aws_caller_identity" "me" {}

locals {
  account = data.aws_caller_identity.me.account_id
  name    = "isekai-dm"
}
