"""Static checks on the Terraform: least privilege, nothing open, nothing secret. (CI also runs terraform validate.)"""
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
    assert "s3:DeleteObject" not in policy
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
    assert not re.search(r'(?i)(password|token|api_key)\s*=\s*"[^"$]{8,}"', body)


def test_terraform_files_are_formatted():
    terraform = shutil.which("terraform")
    if terraform is None:
        pytest.skip("terraform isn't installed (CI checks it)")
    result = subprocess.run([terraform, "fmt", "-check", "-recursive", str(INFRA)], check=False,
                            capture_output=True, text=True)
    assert result.returncode == 0, result.stdout + result.stderr
