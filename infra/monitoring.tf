# Logs, alarms and the budget. Every alarm emails var.alert_email (confirm the subscription email once).

resource "aws_cloudwatch_log_group" "bot" {
  name              = "/isekai-dm/bot"
  retention_in_days = 30
}

resource "aws_cloudwatch_log_group" "db" {
  name              = "/isekai-dm/db"
  retention_in_days = 30
}

resource "aws_sns_topic" "alerts" {
  name = "${local.name}-alerts"
}

resource "aws_sns_topic_subscription" "email" {
  topic_arn = aws_sns_topic.alerts.arn
  protocol  = "email"
  endpoint  = var.alert_email
}

# --- the bot's log lines, counted ------------------------------------------------------------------------------
locals {
  log_metrics = {
    Errors         = "\"ERROR\""
    Heartbeats     = "\"heartbeat\""
    BackupFailures = "\"backup failed\""
  }
}

resource "aws_cloudwatch_log_metric_filter" "bot" {
  for_each       = local.log_metrics
  name           = "${local.name}-${each.key}"
  log_group_name = aws_cloudwatch_log_group.bot.name
  pattern        = each.value
  metric_transformation {
    name          = each.key
    namespace     = local.name
    value         = "1"
    default_value = "0"
  }
}

resource "aws_cloudwatch_metric_alarm" "errors" {
  alarm_name          = "${local.name}-errors"
  alarm_description   = "The bot logged an error. Read it: aws logs tail /isekai-dm/bot --since 1h --filter-pattern ERROR"
  namespace           = local.name
  metric_name         = "Errors"
  statistic           = "Sum"
  period              = 300
  evaluation_periods  = 1
  threshold           = 1
  comparison_operator = "GreaterThanOrEqualToThreshold"
  treat_missing_data  = "notBreaching"
  alarm_actions       = [aws_sns_topic.alerts.arn]
  depends_on          = [aws_cloudwatch_log_metric_filter.bot]
}

resource "aws_cloudwatch_metric_alarm" "quiet" {
  alarm_name          = "${local.name}-quiet"
  alarm_description   = "No heartbeat from the bot for 15 minutes: it is down or stuck. See the runbook."
  namespace           = local.name
  metric_name         = "Heartbeats"
  statistic           = "Sum"
  period              = 300
  evaluation_periods  = 3
  threshold           = 1
  comparison_operator = "LessThanThreshold"
  treat_missing_data  = "breaching"
  alarm_actions       = [aws_sns_topic.alerts.arn]
  ok_actions          = [aws_sns_topic.alerts.arn]
  depends_on          = [aws_cloudwatch_log_metric_filter.bot]
}

resource "aws_cloudwatch_metric_alarm" "backup_failed" {
  alarm_name          = "${local.name}-backup-failed"
  alarm_description   = "Last night's backup failed. See the runbook: Restoring and backups."
  namespace           = local.name
  metric_name         = "BackupFailures"
  statistic           = "Sum"
  period              = 3600
  evaluation_periods  = 1
  threshold           = 1
  comparison_operator = "GreaterThanOrEqualToThreshold"
  treat_missing_data  = "notBreaching"
  alarm_actions       = [aws_sns_topic.alerts.arn]
  depends_on          = [aws_cloudwatch_log_metric_filter.bot]
}

# --- the server's own health checks ---------------------------------------------------------------------------
resource "aws_cloudwatch_metric_alarm" "system_check" {
  alarm_name          = "${local.name}-system-check"
  alarm_description   = "AWS's hardware under the server failed its check; the server is being moved to healthy hardware."
  namespace           = "AWS/EC2"
  metric_name         = "StatusCheckFailed_System"
  dimensions          = { InstanceId = aws_instance.bot.id }
  statistic           = "Maximum"
  period              = 60
  evaluation_periods  = 2
  threshold           = 1
  comparison_operator = "GreaterThanOrEqualToThreshold"
  alarm_actions       = ["arn:aws:automate:${var.region}:ec2:recover", aws_sns_topic.alerts.arn]
}

resource "aws_cloudwatch_metric_alarm" "instance_check" {
  alarm_name          = "${local.name}-instance-check"
  alarm_description   = "The server itself stopped answering its check; it is being rebooted."
  namespace           = "AWS/EC2"
  metric_name         = "StatusCheckFailed_Instance"
  dimensions          = { InstanceId = aws_instance.bot.id }
  statistic           = "Maximum"
  period              = 60
  evaluation_periods  = 3
  threshold           = 1
  comparison_operator = "GreaterThanOrEqualToThreshold"
  alarm_actions       = ["arn:aws:automate:${var.region}:ec2:reboot", aws_sns_topic.alerts.arn]
}

# --- the bill ---------------------------------------------------------------------------------------------------
resource "aws_budgets_budget" "monthly" {
  name         = "${local.name}-monthly"
  budget_type  = "COST"
  limit_amount = tostring(var.monthly_budget_usd)
  limit_unit   = "USD"
  time_unit    = "MONTHLY"

  dynamic "notification" {
    for_each = [80, 100]
    content {
      comparison_operator        = "GREATER_THAN"
      threshold                  = notification.value
      threshold_type             = "PERCENTAGE"
      notification_type          = "ACTUAL"
      subscriber_email_addresses = [var.alert_email]
    }
  }
}
