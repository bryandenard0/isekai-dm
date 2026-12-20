variable "region" {
  description = "The AWS region for everything."
  type        = string
  default     = "us-east-1"
}

variable "instance_type" {
  description = "The server: ARM (Graviton), 2 vCPU and 2 GB for the bot and Postgres."
  type        = string
  default     = "t4g.small"
}

variable "data_volume_gb" {
  description = "The database disk, in GB."
  type        = number
  default     = 10
}

variable "alert_email" {
  description = "Where alarms and budget warnings are emailed (you confirm the subscription once)."
  type        = string
}

variable "github_repo" {
  description = "owner/name of the GitHub repository allowed to deploy (from its main branch only)."
  type        = string
  default     = "bryandenard0/isekai-dm"
}

variable "github_repo_immutable" {
  description = "The same repository as owner@ownerId/name@repoId, for GitHub's immutable OIDC subject claims."
  type        = string
  default     = "bryandenard0@262887123/isekai-dm@1493254180"
}

variable "ssm_prefix" {
  description = "Where the bot's settings and secrets live in SSM Parameter Store."
  type        = string
  default     = "/isekai-dm/prod"
}

variable "monthly_budget_usd" {
  description = "The AWS budget that emails a warning at 80% and 100%."
  type        = number
  default     = 30
}
