#!/usr/bin/env bash
# The nightly backup: every table, gzipped JSON, to the S3 backup bucket. Run by isekai-backup.timer.
# The bot's image writes it, so its log lines (and "backup failed") reach CloudWatch like the bot's own.
set -euo pipefail

# shellcheck source=/dev/null
. /srv/isekai/deploy.env
TAG="$(cat /srv/isekai/current_tag)"
export SSM_PREFIX AWS_REGION
IMAGE="$ECR_REPO:$TAG" docker compose -f /srv/isekai/deploy/compose.prod.yml run --rm --no-deps \
  -e BACKUP_URL="$BACKUP_URL" bot isekai-dm backup
