# The bot's secrets. Terraform only creates each one with the placeholder "set-me" and never changes it again:
# you put the real values in with `aws ssm put-parameter --overwrite` (see the runbook), so they never reach
# Terraform's state or this repository. The bot treats "set-me" as not set.

locals {
  secrets = {
    DISCORD_TOKEN     = "The bot token from the Discord developer portal"
    DB_PASSWORD       = "The Postgres password (made up once; see the runbook)"
    ANTHROPIC_API_KEY = "The Claude API key (from Jan 23; until then the bot runs an offline DM)"
    OPENAI_API_KEY    = "The OpenAI API key, for portraits (without it no one is painted)"
  }
}

resource "aws_ssm_parameter" "secret" {
  for_each    = local.secrets
  name        = "${var.ssm_prefix}/${each.key}"
  description = each.value
  type        = "SecureString"
  value       = "set-me"
  lifecycle {
    ignore_changes = [value]
  }
}

# Not a secret: where the bot keeps the players' portraits.
resource "aws_ssm_parameter" "art_url" {
  name        = "${var.ssm_prefix}/ART_URL"
  description = "Where players' portraits are kept"
  type        = "String"
  value       = "s3://${aws_s3_bucket.backups.bucket}/portraits/"
}
