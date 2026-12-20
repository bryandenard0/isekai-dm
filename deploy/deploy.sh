#!/usr/bin/env bash
# Start one image tag on the server, wait for it to report healthy, and go back to the previous tag if it doesn't.
# Run by isekai-deploy (which pulls the image and unpacks these files), from the GitHub deploy workflow over SSM.
set -euo pipefail

TAG="${1:?usage: deploy.sh <image tag>}"
# shellcheck source=/dev/null
. /srv/isekai/deploy.env            # AWS_REGION, ECR_REPO, SSM_PREFIX, BACKUP_URL (written at first boot)
HERE=/srv/isekai/deploy
COMPOSE=(docker compose -f "$HERE/compose.prod.yml")
export SSM_PREFIX AWS_REGION

# The database password, from SSM, readable only by root and the postgres user inside its container (uid 999).
install -d -m 700 /srv/isekai/secrets
umask 077
aws ssm get-parameter --region "$AWS_REGION" --name "$SSM_PREFIX/DB_PASSWORD" --with-decryption \
  --query Parameter.Value --output text > /srv/isekai/secrets/db_password.new
if [ "$(cat /srv/isekai/secrets/db_password.new)" = "set-me" ]; then
  echo "DB_PASSWORD is still Terraform's placeholder: put the real one first (see the runbook)." >&2
  exit 1
fi
chown 999:999 /srv/isekai/secrets/db_password.new
chmod 400 /srv/isekai/secrets/db_password.new
mv /srv/isekai/secrets/db_password.new /srv/isekai/secrets/db_password

# The nightly backup timer.
install -m 644 "$HERE/isekai-backup.service" "$HERE/isekai-backup.timer" /etc/systemd/system/
systemctl daemon-reload
systemctl enable --now isekai-backup.timer

PREVIOUS="$(cat /srv/isekai/current_tag 2>/dev/null || true)"
start() {
  IMAGE="$ECR_REPO:$1" "${COMPOSE[@]}" up -d --remove-orphans
}

echo "Starting $TAG (previous: ${PREVIOUS:-none})"
# compose.prod.yml requires IMAGE, so every compose call below needs it (ps and logs too, not only up).
export IMAGE="$ECR_REPO:$TAG"
start "$TAG"
for _ in $(seq 1 36); do              # up to 3 minutes
  sleep 5
  status="$(docker inspect -f '{{.State.Health.Status}}' "$("${COMPOSE[@]}" ps -q bot)" 2>/dev/null || echo starting)"
  if [ "$status" = "healthy" ]; then
    echo "$TAG" > /srv/isekai/current_tag
    docker image prune -af --filter "until=168h" > /dev/null || true
    echo "Deployed $TAG: healthy."
    exit 0
  fi
done

echo "$TAG didn't report healthy within 3 minutes." >&2
"${COMPOSE[@]}" logs --tail 50 bot >&2 || true
if [ -n "$PREVIOUS" ] && [ "$PREVIOUS" != "$TAG" ]; then
  echo "Going back to $PREVIOUS." >&2
  start "$PREVIOUS"
fi
exit 1
