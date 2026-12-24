"""Static checks on the server's files and the workflows: nothing secret, nothing open, and the scripts parse."""
import re
import shutil
import subprocess
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
DEPLOY = ROOT / "deploy"
SCRIPTS = ["deploy.sh", "backup.sh", "user_data.sh"]
TEMPLATE_VARS = {"region", "ecr_repo", "ssm_prefix", "backup_url", "data_volume_id_nodash"}
SECRETISH = re.compile(r"(xox[bp]-|sk-ant-|AKIA[0-9A-Z]{16}|BEGIN [A-Z ]*PRIVATE KEY|MT[A-Za-z0-9]{20,}\.)")


def text(name: str) -> str:
    return (DEPLOY / name).read_text(encoding="utf-8")


def rendered_user_data() -> str:
    """user_data.sh as Terraform's templatefile would render it, with stand-in values."""
    out = re.sub(r"(?<!\$)\$\{([a-z_]+)\}", lambda m: f"STANDIN_{m[1]}", text("user_data.sh"))
    return out.replace("$${", "${")


def test_the_compose_file_runs_an_image_with_no_secrets():
    c = text("compose.prod.yml")
    assert "image: ${IMAGE:?" in c and "build:" not in c
    bot = c.split("  db:")[0]
    env = re.findall(r"^      ([A-Z_]+):", bot.split("environment:")[1].split("depends_on")[0], re.MULTILINE)
    assert env == ["SSM_PREFIX", "AWS_REGION", "HEARTBEAT_FILE"]
    assert c.count("driver: awslogs") == 2 and "awslogs-group: /isekai-dm/bot" in c and "/isekai-dm/db" in c
    assert "POSTGRES_PASSWORD_FILE: /run/secrets/db_password" in c and "POSTGRES_PASSWORD:" not in c
    assert "/srv/isekai/pgdata:/var/lib/postgresql/data" in c
    assert c.count("restart: unless-stopped") == 2


def test_deploy_waits_for_health_and_rolls_back():
    d = text("deploy.sh")
    assert 'TAG="${1:?' in d
    assert "--with-decryption" in d and "chmod 400" in d and "umask 077" in d
    assert "seq 1 36" in d and "sleep 5" in d and "State.Health.Status" in d
    assert 'start "$PREVIOUS"' in d and d.rstrip().endswith("exit 1")
    assert "> /srv/isekai/current_tag" in d


def test_every_compose_call_in_the_deploy_has_the_image():
    # compose.prod.yml requires IMAGE (${IMAGE:?}); a call without it fails, and the first real deploy read that
    # failure as "still starting" until it gave up on a healthy bot.
    lines = text("deploy.sh").splitlines()
    exported = next((i for i, line in enumerate(lines) if line.startswith('export IMAGE="$ECR_REPO:')), None)
    for i, line in enumerate(lines):
        if '"${COMPOSE[@]}"' in line and "IMAGE=" not in line:
            assert exported is not None and exported < i, f"line {i + 1} runs compose without IMAGE: {line.strip()}"


def test_the_backup_runs_nightly_through_the_bot_image():
    assert "OnCalendar=*-*-* 04:00:00 UTC" in text("isekai-backup.timer")
    assert "ExecStart=/srv/isekai/deploy/backup.sh" in text("isekai-backup.service")
    assert "isekai-dm backup" in text("backup.sh")


def test_first_boot_formats_only_a_blank_disk_and_mounts_by_uuid():
    u = text("user_data.sh")
    assert 'if ! blkid "$DISK"' in u and "mkfs.xfs" in u
    assert "UUID=$UUID /srv/isekai" in u
    assert "sha256sum -c" in u
    assert "/usr/local/bin/isekai-deploy" in u and "docker cp" in u


def test_the_template_uses_only_known_values():
    found = set(re.findall(r"(?<!\$)\$\{([a-z_]+)\}", text("user_data.sh")))
    assert found == TEMPLATE_VARS
    assert "%{" not in text("user_data.sh")


@pytest.mark.parametrize("name", SCRIPTS)
def test_scripts_are_strict(name):
    lines = text(name).splitlines()
    assert lines[0] == "#!/usr/bin/env bash"
    assert "set -euo pipefail" in lines[:6]


@pytest.mark.parametrize("name", SCRIPTS)
def test_scripts_parse(name, tmp_path):
    bash = shutil.which("bash")
    if bash is None:
        pytest.skip("no bash")
    body = rendered_user_data() if name == "user_data.sh" else text(name)
    f = tmp_path / name
    f.write_bytes(body.encode("utf-8"))
    result = subprocess.run([bash, "-n", str(f)], check=False, capture_output=True, text=True)
    assert result.returncode == 0, result.stderr


def test_server_files_have_unix_line_endings():
    for f in DEPLOY.iterdir():
        assert b"\r\n" not in f.read_bytes(), f.name


@pytest.mark.parametrize("path", sorted(p for p in DEPLOY.iterdir()))
def test_nothing_secret_or_open(path):
    body = path.read_text(encoding="utf-8")
    assert not SECRETISH.search(body)
    assert "0.0.0.0/0" not in body
    assert not re.search(r"(?i)(password|token|api_key)\s*[:=]\s*['\"]?[A-Za-z0-9]{8,}", body)


# --- the GitHub workflows -------------------------------------------------------------------------------------------
WORKFLOWS = ROOT / ".github" / "workflows"


def workflow(name: str) -> str:
    return (WORKFLOWS / name).read_text(encoding="utf-8")


@pytest.mark.parametrize("name", ["ci.yml", "deploy.yml"])
def test_workflows_hold_no_aws_secrets_and_pin_their_actions(name):
    w = workflow(name)
    assert "secrets." not in w and "aws-access-key-id" not in w and "AWS_SECRET" not in w
    for action in re.findall(r"uses: ([\w./-]+@[\w.]+)", w):
        assert re.search(r"@(v\d+|[0-9a-f]{40})$", action), action
    assert "\t" not in w


def test_only_the_deploy_job_gets_an_aws_identity():
    w = workflow("deploy.yml")
    top = w.split("jobs:")[0]
    assert "permissions:\n  contents: read\n" in top and "id-token" not in top
    deploy = w.split("\n  deploy:")[1]
    assert "permissions:\n      id-token: write\n      contents: read\n" in deploy
    assert w.count("id-token: write") == 1
    assert "id-token" not in workflow("ci.yml")


def test_deploys_wait_for_ci_never_overlap_and_can_roll_back():
    w = workflow("deploy.yml")
    assert "needs: [ci, ready]" in w and "uses: ./.github/workflows/ci.yml" in w
    assert "concurrency:\n  group: deploy\n  cancel-in-progress: false" in w
    assert "workflow_dispatch:" in w and "tag:" in w
    assert "platforms: linux/arm64" in w
    assert "/usr/local/bin/isekai-deploy $TAG" in w and "Key=tag:App,Values=isekai-dm" in w
    assert '[ "$STATUS" = "Success" ]' in w


def test_the_deploy_says_so_when_aws_isnt_set_up():
    w = workflow("deploy.yml")
    assert "if: needs.ready.outputs.ready == 'true'" in w and "AWS_DEPLOY_ROLE isn't set" in w


def test_ci_runs_the_same_checks_as_here():
    w = workflow("ci.yml")
    for step in ("ruff check .", "pytest -q", 'pip install -e ".[dev,bot,ai]"', "terraform fmt -check -recursive infra", "terraform validate",
                 "workflow_call:", 'python-version: "3.12"', "docker build -t isekai-dm:ci ."):
        assert step in w


def test_the_deploy_command_names_match_the_server():
    w = workflow("deploy.yml")
    assert "REPOSITORY: isekai-dm" in w
    assert 'name                 = local.name' in (ROOT / "infra" / "ecr.tf").read_text(encoding="utf-8")
    assert "/usr/local/bin/isekai-deploy" in text("user_data.sh")


# --- the runbook -----------------------------------------------------------------------------------------------------
def test_the_runbook_covers_every_secret_and_alarm():
    runbook = (ROOT / "docs" / "runbook.md").read_text(encoding="utf-8")
    infra = ROOT / "infra"
    ssm = (infra / "ssm.tf").read_text(encoding="utf-8")
    for name in re.findall(r"^    ([A-Z_]+)\s+=", ssm, re.MULTILINE):
        assert name in runbook, name
    monitoring = (infra / "monitoring.tf").read_text(encoding="utf-8")
    for suffix in re.findall(r'alarm_name\s+= "\$\{local.name\}-([a-z-]+)"', monitoring):
        assert f"`isekai-dm-{suffix}`" in runbook, suffix
    for output in re.findall(r'^output "([a-z_]+)"', "".join(p.read_text(encoding="utf-8") for p in infra.glob("*.tf")),
                             re.MULTILINE):
        assert output in runbook, output
    assert "AWS_DEPLOY_ROLE" in runbook and "set-me" in runbook and "## Turning on the AI DM" in runbook


def test_the_runbook_never_asks_for_a_secret_on_the_command_line():
    runbook = (ROOT / "docs" / "runbook.md").read_text(encoding="utf-8")
    for line in runbook.splitlines():
        if "put-parameter" in line and "DISCORD_TOKEN" in line:
            assert "Read-Host" in line and "-AsSecureString" in line
    assert not SECRETISH.search(runbook)
