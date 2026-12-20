#!/usr/bin/env bash
# First boot. A Terraform template: Terraform fills in its own values, and a doubled dollar sign becomes bash's.
# Installs Docker and Compose, mounts the database disk, and writes the isekai-deploy command that the GitHub
# deploy workflow runs over SSM. No secrets here: those stay in SSM Parameter Store.
set -euo pipefail

dnf install -y docker
systemctl enable --now docker

# Docker Compose, a pinned release, checked against the checksum published with it.
COMPOSE_VERSION=v2.39.2
COMPOSE_URL="https://github.com/docker/compose/releases/download/$COMPOSE_VERSION/docker-compose-linux-aarch64"
mkdir -p /usr/libexec/docker/cli-plugins
cd /usr/libexec/docker/cli-plugins
curl -fsSLo docker-compose "$COMPOSE_URL"
curl -fsSLo docker-compose.sha256 "$COMPOSE_URL.sha256"
echo "$(cut -d' ' -f1 docker-compose.sha256)  docker-compose" | sha256sum -c -
chmod 755 docker-compose

# The database disk: wait for it, format it only if it is blank, mount it by UUID.
DISK=/dev/disk/by-id/nvme-Amazon_Elastic_Block_Store_${data_volume_id_nodash}
for _ in $(seq 1 60); do [ -e "$DISK" ] && break; sleep 5; done
[ -e "$DISK" ] || { echo "The data volume never appeared." >&2; exit 1; }
if ! blkid "$DISK" > /dev/null 2>&1; then
  mkfs.xfs "$DISK"
fi
mkdir -p /srv/isekai
UUID="$(blkid -s UUID -o value "$DISK")"
grep -q "$UUID" /etc/fstab || echo "UUID=$UUID /srv/isekai xfs defaults,nofail 0 2" >> /etc/fstab
mount -a
mkdir -p /srv/isekai/pgdata

cat > /srv/isekai/deploy.env <<ENV
AWS_REGION=${region}
ECR_REPO=${ecr_repo}
SSM_PREFIX=${ssm_prefix}
BACKUP_URL=${backup_url}
ENV
chmod 600 /srv/isekai/deploy.env

# isekai-deploy <tag>: pull the image, unpack the deploy files it carries, and run its deploy.sh.
cat > /usr/local/bin/isekai-deploy <<'STUB'
#!/usr/bin/env bash
set -euo pipefail
TAG="$${1:?usage: isekai-deploy <image tag>}"
. /srv/isekai/deploy.env
aws ecr get-login-password --region "$AWS_REGION" | docker login --username AWS --password-stdin "$${ECR_REPO%%/*}"
docker pull "$ECR_REPO:$TAG"
NEW="$(mktemp -d /srv/isekai/deploy.XXXXXX)"
CID="$(docker create "$ECR_REPO:$TAG")"
docker cp "$CID:/app/deploy/." "$NEW"
docker rm "$CID" > /dev/null
chmod 755 "$NEW"/*.sh
rm -rf /srv/isekai/deploy.previous
if [ -d /srv/isekai/deploy ]; then mv /srv/isekai/deploy /srv/isekai/deploy.previous; fi
mv "$NEW" /srv/isekai/deploy
exec /srv/isekai/deploy/deploy.sh "$TAG"
STUB
chmod 755 /usr/local/bin/isekai-deploy
echo "isekai-dm: first boot done; waiting for the first deploy."
