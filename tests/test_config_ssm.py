import pytest

from isekai_dm.bot.config import SettingsError, load_settings, ssm_values

PREFIX = "/isekai-dm/prod"


class FakeSsm:
    def __init__(self, pages, error=None):
        self.pages, self.error, self.calls = pages, error, []

    def get_parameters_by_path(self, **kwargs):
        self.calls.append(kwargs)
        if self.error:
            raise self.error
        i = int(kwargs.get("NextToken", "0"))
        page = {"Parameters": [{"Name": f"{PREFIX}/{k}", "Value": v} for k, v in self.pages[i].items()]}
        if i + 1 < len(self.pages):
            page["NextToken"] = str(i + 1)
        return page


def test_ssm_values_pages_and_decrypts():
    fake = FakeSsm([{"DISCORD_TOKEN": "tok"}, {"ADVENTURES_CHANNEL": "quests"}])
    assert ssm_values(PREFIX, fake) == {"DISCORD_TOKEN": "tok", "ADVENTURES_CHANNEL": "quests"}
    assert fake.calls[0] == {"Path": PREFIX, "Recursive": False, "WithDecryption": True}
    assert fake.calls[1]["NextToken"] == "1"


def test_environment_beats_ssm_beats_dotenv():
    fake = FakeSsm([{"ADVENTURES_CHANNEL": "from-ssm", "ADMIN_ROLE": "ssm-admins", "LOG_LEVEL": "debug",
                     "DB_PASSWORD": "pw"}])
    s = load_settings(env={"SSM_PREFIX": PREFIX, "ADVENTURES_CHANNEL": "from-env", "ADMIN_ROLE": ""},
                      dotenv={"ADMIN_ROLE": "dotenv-admins", "ADMIN_CHANNEL": "dotenv-desk"},
                      ssm_client=lambda: fake)
    assert s.adventures_channel == "from-env"
    assert s.admin_role == "ssm-admins"            # an empty environment value doesn't hide SSM
    assert s.admin_channel == "dotenv-desk"
    assert s.log_level == "DEBUG"


def test_no_prefix_no_client():
    def boom():
        raise AssertionError("no client should be made")
    s = load_settings(env={}, dotenv={"ADVENTURES_CHANNEL": "local"}, ssm_client=boom)
    assert s.adventures_channel == "local"


def test_an_ssm_error_names_the_prefix_not_the_values():
    class AccessDenied(Exception):
        pass
    fake = FakeSsm([], error=AccessDenied("User is not authorized; token tok-123"))
    with pytest.raises(SettingsError) as e:
        load_settings(env={"SSM_PREFIX": PREFIX}, dotenv={}, ssm_client=lambda: fake)
    assert str(e.value) == f"Couldn't read settings from SSM under {PREFIX}: AccessDenied"


def test_the_database_url_is_built_from_the_password():
    fake = FakeSsm([{"DB_PASSWORD": "p@ss word"}])
    s = load_settings(env={"SSM_PREFIX": PREFIX}, dotenv={}, ssm_client=lambda: fake)
    assert s.database_url == "postgresql://isekai:p%40ss%20word@db:5432/isekai"
    explicit = load_settings(env={"SSM_PREFIX": PREFIX, "DATABASE_URL": "sqlite:///x.db"}, dotenv={},
                             ssm_client=lambda: fake)
    assert explicit.database_url == "sqlite:///x.db"
    assert "p@ss" not in repr(s)


def test_a_boto_style_error_reports_its_code():
    class ClientError(Exception):
        def __init__(self):
            super().__init__("secret stuff")
            self.response = {"Error": {"Code": "ParameterNotFound", "Message": "secret stuff"}}
    with pytest.raises(SettingsError, match="ParameterNotFound$"):
        load_settings(env={"SSM_PREFIX": PREFIX}, dotenv={}, ssm_client=lambda: FakeSsm([], error=ClientError()))


def test_terraforms_placeholder_counts_as_not_set():
    fake = FakeSsm([{"DISCORD_TOKEN": "set-me", "ANTHROPIC_API_KEY": "set-me", "DB_PASSWORD": "pw"}])
    s = load_settings(env={"SSM_PREFIX": PREFIX}, dotenv={}, ssm_client=lambda: fake)
    assert s.discord_token == "" and s.anthropic_api_key == ""


def test_on_aws_there_is_no_quiet_sqlite_fallback():
    fake = FakeSsm([{"DISCORD_TOKEN": "tok", "DB_PASSWORD": "set-me"}])
    with pytest.raises(SettingsError, match="put DB_PASSWORD under /isekai-dm/prod"):
        load_settings(env={"SSM_PREFIX": PREFIX}, dotenv={}, ssm_client=lambda: fake)


class _FakeBoto3:
    def __init__(self):
        self.calls = []

    def client(self, service, region_name=None):
        self.calls.append((service, region_name))
        return object()


def test_the_boto3_clients_are_given_the_servers_region(monkeypatch):
    # boto3 reads AWS_DEFAULT_REGION, not AWS_REGION; the server sets AWS_REGION, so it must be passed on.
    import sys

    from isekai_dm.bot.config import _boto3_ssm, aws_region
    from isekai_dm.cli_bot import _s3_for
    fake = _FakeBoto3()
    monkeypatch.setitem(sys.modules, "boto3", fake)
    monkeypatch.setenv("AWS_REGION", "us-east-1")
    monkeypatch.delenv("AWS_DEFAULT_REGION", raising=False)
    _boto3_ssm()
    _s3_for("s3://bucket/nightly")
    assert fake.calls == [("ssm", "us-east-1"), ("s3", "us-east-1")]
    assert aws_region({"AWS_DEFAULT_REGION": "eu-west-1"}) == "eu-west-1"
    assert aws_region({"AWS_REGION": "us-east-1", "AWS_DEFAULT_REGION": "eu-west-1"}) == "us-east-1"
    assert aws_region({}) is None
