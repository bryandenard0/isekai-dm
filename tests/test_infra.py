import re
import shutil
import subprocess
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
INFRA = ROOT / "infra"
TF = sorted(INFRA.rglob("*.tf"))
SECRETISH = re.compile(r"(xox[bp]-|sk-ant-|AKIA[0-9A-Z]{16}|BEGIN [A-Z ]*PRIVATE KEY|MT[A-Za-z0-9]{20,}\.)")


def tf(name: str) -> str:
    return (INFRA / name).read_text(encoding="utf-8")


def block(source: str, kind: str, name: str) -> str:
    """The text of one `resource "kind" "name" { ... }` or `data` block, by brace matching."""
    m = re.search(rf'^(resource|data) "{kind}" "{name}" \{{', source, re.MULTILINE)
    assert m, f"{kind}.{name} not found"
    depth, i = 0, m.end() - 1
    for j in range(i, len(source)):
        depth += {"{": 1, "}": -1}.get(source[j], 0)
        if depth == 0:
            return source[m.start():j + 1]
    raise AssertionError("unbalanced braces")


def statement(policy: str, sid: str) -> str:
    m = re.search(rf'sid\s+= "{sid}"(.*?)(?=\n  statement|\Z)', policy, re.DOTALL)
    assert m, f"statement {sid} not found"
    return m[1]


def all_tf() -> str:
    return "\n".join(p.read_text(encoding="utf-8") for p in TF)


def test_no_inbound_traffic():
    text = all_tf()
    assert "ingress" not in text and "aws_vpc_security_group_ingress_rule" not in text
    for p in TF:
        for line in p.read_text(encoding="utf-8").splitlines():
            if "0.0.0.0/0" in line:
                assert line.strip().startswith(("cidr_ipv4", "cidr_block")), f"{p.name}: {line}"
    assert block(tf("network.tf"), "aws_default_security_group", "default").count("\n") == 2   # no rules


def test_the_instance_is_locked_down():
    inst = block(tf("instance.tf"), "aws_instance", "bot")
    assert 'http_tokens                 = "required"' in inst
    assert "http_put_response_hop_limit = 2" in inst
    assert "encrypted   = true" in inst
    data = block(tf("instance.tf"), "aws_ebs_volume", "data")
    assert "encrypted         = true" in data and "prevent_destroy = true" in data
    assert "ignore_changes = [ami]" in inst


def test_the_server_role_is_least_privilege():
    policy = block(tf("iam.tf"), "aws_iam_policy_document", "bot")
    assert "AmazonSSMManagedInstanceCore" in tf("iam.tf")
    assert "aws_ecr_repository.bot.arn" in statement(policy, "EcrPull")
    settings = statement(policy, "OwnSettings")
    assert "parameter${var.ssm_prefix}" in settings and '"*"' not in settings
    assert "ssm:PutParameter" not in policy and "ssm:*" not in policy
    kms = statement(policy, "DecryptSettingsThroughSsm")
    assert "kms:ViaService" in kms and "ssm.${var.region}.amazonaws.com" in kms
    assert "${aws_s3_bucket.backups.arn}/*" in statement(policy, "Backups")
    # The bot forgets portraits, and can never delete a backup.
    assert policy.count("s3:Delete") == 1 and "s3:*" not in policy
    forget = statement(policy, "ForgetPortraits")
    assert "${aws_s3_bucket.backups.arn}/portraits/*" in forget and forget.count("arn") == 1
    assert "log-group:/isekai-dm/*" in statement(policy, "Logs")
    # Only GetAuthorizationToken (which has no resource) may use "*".
    assert policy.count('resources = ["*"]') == 1 and '"ecr:GetAuthorizationToken"' in statement(policy, "EcrLogin")


def test_state_and_backups_are_private_encrypted_and_versioned():
    assert "use_lockfile = true" in tf("main.tf") and "encrypt      = true" in tf("main.tf")
    for source, name in ((tf("bootstrap/main.tf"), "state"), (tf("backups.tf"), "backups")):
        assert 'status = "Enabled"' in block(source, "aws_s3_bucket_versioning", name)
        assert '"AES256"' in block(source, "aws_s3_bucket_server_side_encryption_configuration", name)
        pab = block(source, "aws_s3_bucket_public_access_block", name)
        assert pab.count("= true") == 4
    assert "aws:SecureTransport" in tf("backups.tf")
    assert "days = 30" in tf("backups.tf")


def test_images_are_immutable_and_scanned():
    repo = block(tf("ecr.tf"), "aws_ecr_repository", "bot")
    assert '"IMMUTABLE"' in repo and "scan_on_push = true" in repo


@pytest.mark.parametrize("path", TF, ids=lambda p: str(p.relative_to(INFRA)))
def test_nothing_secret(path):
    body = path.read_text(encoding="utf-8")
    assert not SECRETISH.search(body)
    assert not re.search(r'(?i)(password|token|api_key)\s*=\s*"[^"\s$]{8,}"', body)


def test_terraform_files_are_formatted():
    terraform = shutil.which("terraform")
    if terraform is None:
        pytest.skip("terraform isn't installed (CI checks it)")
    result = subprocess.run([terraform, "fmt", "-check", "-recursive", str(INFRA)], check=False,
                            capture_output=True, text=True)
    assert result.returncode == 0, result.stdout + result.stderr


def test_secrets_are_placeholders_terraform_never_changes():
    ssm = tf("ssm.tf")
    param = block(ssm, "aws_ssm_parameter", "secret")
    assert 'type        = "SecureString"' in param and 'value       = "set-me"' in param
    assert "ignore_changes = [value]" in param
    for name in ("DISCORD_TOKEN", "DB_PASSWORD", "ANTHROPIC_API_KEY"):
        assert f"{name} " in ssm


def test_the_placeholder_matches_the_bot():
    from isekai_dm.bot.config import PLACEHOLDER
    assert f'value       = "{PLACEHOLDER}"' in tf("ssm.tf")
    assert f'= "{PLACEHOLDER}" ]' in (ROOT / "deploy" / "deploy.sh").read_text(encoding="utf-8")


def test_the_alarms():
    mon = tf("monitoring.tf")
    quiet = block(mon, "aws_cloudwatch_metric_alarm", "quiet")
    assert 'treat_missing_data  = "breaching"' in quiet and "evaluation_periods  = 3" in quiet
    assert '"LessThanThreshold"' in quiet
    assert "ec2:recover" in block(mon, "aws_cloudwatch_metric_alarm", "system_check")
    assert "ec2:reboot" in block(mon, "aws_cloudwatch_metric_alarm", "instance_check")
    for name in ("errors", "quiet", "backup_failed", "system_check", "instance_check"):
        assert "aws_sns_topic.alerts.arn" in block(mon, "aws_cloudwatch_metric_alarm", name)
    for name in ("bot", "db"):
        assert "retention_in_days = 30" in block(mon, "aws_cloudwatch_log_group", name)


def test_the_log_patterns_match_the_bots_lines():
    from isekai_dm.bot.logs import HEARTBEAT_EVERY
    mon = tf("monitoring.tf")
    assert 'Heartbeats     = "\\"heartbeat\\""' in mon and 'BackupFailures = "\\"backup failed\\""' in mon
    assert HEARTBEAT_EVERY * 3 <= 900                   # the quiet alarm's 15 minutes cover three heartbeats
    assert "backup failed: " in (ROOT / "src/isekai_dm/cli_bot.py").read_text(encoding="utf-8")


def test_the_budget_and_snapshots():
    mon = tf("monitoring.tf")
    budget = block(mon, "aws_budgets_budget", "monthly")
    assert "for_each = [80, 100]" in budget and "var.alert_email" in budget
    dlm = block(tf("backups.tf"), "aws_dlm_lifecycle_policy", "data")
    assert "target_tags    = { Backup = local.name }" in dlm and "count = 7" in dlm
    assert "Backup = local.name" in block(tf("instance.tf"), "aws_ebs_volume", "data")


def test_only_main_of_this_repository_can_deploy():
    gh = tf("github_oidc.tf")
    trust = block(gh, "aws_iam_policy_document", "github_trust")
    assert '"repo:${var.github_repo}:ref:refs/heads/main"' in trust
    assert '"repo:${var.github_repo_immutable}:ref:refs/heads/main"' in trust     # immutable subject claims
    assert 'values   = ["sts.amazonaws.com"]' in trust
    assert "StringLike" not in trust and "*" not in trust.split("sub")[1]      # no wildcard owner or branch
    assert 'default     = "bryandenard0/isekai-dm"' in tf("variables.tf")
    assert 'default     = "bryandenard0@262887123/isekai-dm@1493254180"' in tf("variables.tf")


def test_the_deploy_role_is_narrow():
    policy = block(tf("github_oidc.tf"), "aws_iam_policy_document", "deploy")
    assert "aws_ecr_repository.bot.arn" in statement(policy, "EcrPush")
    send = statement(policy, "RunTheDeployOnTheServer")
    assert "ssm:resourceTag/App" in send and "[local.name]" in send
    assert "document/AWS-RunShellScript" in statement(policy, "WithTheShellDocumentOnly")
    for forbidden in ("iam:", "ssm:GetParameter", "ssm:PutParameter", "s3:", "ec2:Terminate", "ssm:StartSession"):
        assert forbidden not in policy
    assert "ecr:DeleteRepository" not in policy and "ecr:BatchDeleteImage" not in policy


def test_portraits_never_expire():
    rules = block(tf("backups.tf"), "aws_s3_bucket_lifecycle_configuration", "backups").split("rule {")[1:]
    nightly, portraits = rules
    assert 'prefix = "nightly/"' in nightly and "days = 30" in nightly
    assert 'prefix = "portraits/"' in portraits and not re.search(r"^\s*days\s*=", portraits, re.MULTILINE)
    assert "noncurrent_days = 30" in portraits
    assert "/portraits/" in tf("ssm.tf") and "/nightly/" in tf("instance.tf")


def test_local_docker_keeps_its_portraits():
    compose, dockerfile = ((ROOT / f).read_text(encoding="utf-8") for f in ("docker-compose.yml", "Dockerfile"))
    assert "ART_URL: /data/art" in compose and "- art:/data/art" in compose and "\n  art:" in compose
    assert dockerfile.index("mkdir -p /data/art") < dockerfile.index("USER isekai")
