output "instance_id" {
  description = "The server (for `aws ssm start-session --target <this>`)."
  value       = aws_instance.bot.id
}

output "ecr_repository_url" {
  description = "Where the deploy workflow pushes images."
  value       = aws_ecr_repository.bot.repository_url
}

output "backup_bucket" {
  description = "The nightly backups."
  value       = aws_s3_bucket.backups.bucket
}

output "ssm_prefix" {
  description = "Put the bot's secrets under this path."
  value       = var.ssm_prefix
}
