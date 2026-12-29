"""Out of the box RepoLens runs as production: it refuses known or missing secrets, keeps the encryption key separate
from the sign-in secret, and the Compose files publish nothing but the web app beyond this machine."""

import asyncio
import os
from pathlib import Path

import pytest
import yaml
from cryptography.fernet import Fernet, InvalidToken

from repolens import config, security

ROOT = Path(__file__).resolve().parents[2]
GOOD_JWT = "k" * 20 + "Qx81ZpLm09vT4rWs"  # 36 characters, no example words
GOOD_KEY = Fernet.generate_key().decode()


def boot():
    from repolens.main import lifespan

    async def run():
        async with lifespan(None):  # type: ignore[arg-type]
            pass

    asyncio.run(run())


@pytest.fixture
def prod(monkeypatch):
    monkeypatch.setenv("REPOLENS_ENV", "prod")
    monkeypatch.delenv("REPOLENS_SECRET_KEY", raising=False)
    monkeypatch.delenv("REPOLENS_SECRETS_FILE", raising=False)

    def use(**env):
        for k, v in env.items():
            if v is None:
                monkeypatch.delenv(k, raising=False)
            else:
                monkeypatch.setenv(k, v)
        config.get_settings.cache_clear()
        return config.get_settings()

    return use


def test_the_built_in_defaults_are_production_with_no_secret(monkeypatch):
    for k in ("REPOLENS_ENV", "REPOLENS_JWT_SECRET", "REPOLENS_SECRET_KEY", "REPOLENS_SECRETS_FILE"):
        monkeypatch.delenv(k, raising=False)
    s = config.Settings(_env_file=None)  # type: ignore[call-arg]
    assert s.env == "prod" and s.jwt_secret == "" and s.secret_key == "" and s.secrets_file == ""
    assert "dev-insecure" not in Path(config.__file__).read_text().split("_PLACEHOLDERS")[0]


@pytest.mark.parametrize(
    "jwt, key, why",
    [
        (None, GOOD_KEY, "REPOLENS_JWT_SECRET is not set"),
        ("dev-insecure-change-me", GOOD_KEY, "example value"),
        ("change-me-to-a-long-random-string", GOOD_KEY, "example value"),
        ("REPLACE-ME-long-random-REPLACE-ME-long", GOOD_KEY, "example value"),
        ("short-but-random-81Zp", GOOD_KEY, "at least 32"),
        (GOOD_JWT, None, "REPOLENS_SECRET_KEY is not set"),
        (GOOD_JWT, "REPLACE-ME-fernet-key", "not a Fernet key"),
    ],
)
def test_production_refuses_to_start_without_real_secrets(prod, jwt, key, why):
    prod(REPOLENS_JWT_SECRET=jwt, REPOLENS_SECRET_KEY=key)
    with pytest.raises(RuntimeError, match=why):
        boot()


def test_production_starts_with_real_secrets(prod, session):
    s = prod(REPOLENS_JWT_SECRET=GOOD_JWT, REPOLENS_SECRET_KEY=GOOD_KEY)
    assert config.secret_problems(s) == []
    boot()


def test_the_same_value_for_both_secrets_is_refused(prod):
    key = Fernet.generate_key().decode()
    s = prod(REPOLENS_JWT_SECRET=key, REPOLENS_SECRET_KEY=key)
    assert any("must not be the same" in p for p in config.secret_problems(s))


def test_encryption_uses_the_secret_key_not_one_derived_from_the_sign_in_secret(prod):
    prod(REPOLENS_JWT_SECRET=GOOD_JWT, REPOLENS_SECRET_KEY=GOOD_KEY)
    token = security.encrypt_secret("ghp_example")
    assert Fernet(GOOD_KEY.encode()).decrypt(token.encode()) == b"ghp_example"
    with pytest.raises(InvalidToken):
        security._derived_key(GOOD_JWT).decrypt(token.encode())


def test_secrets_saved_before_the_upgrade_can_still_be_read(prod):
    old = security._derived_key(GOOD_JWT).encrypt(b"jira-token").decode()  # what an empty secret_key used to write
    prod(REPOLENS_JWT_SECRET=GOOD_JWT, REPOLENS_SECRET_KEY=GOOD_KEY)
    assert security.decrypt_secret(old) == "jira-token"
    from_old_defaults = security._derived_key(security.LEGACY_DEV_JWT_SECRET).encrypt(b"gh-token").decode()
    assert security.decrypt_secret(from_old_defaults) == "gh-token"  # a Compose install that ran in dev mode before
    prod(REPOLENS_SECRET_KEY_LEGACY_FALLBACK="false")
    for token in (old, from_old_defaults):
        with pytest.raises(InvalidToken):
            security.decrypt_secret(token)


def test_production_never_derives_an_encryption_key(prod):
    prod(REPOLENS_JWT_SECRET=GOOD_JWT, REPOLENS_SECRET_KEY=None)
    with pytest.raises(RuntimeError, match="REPOLENS_SECRET_KEY"):
        security.encrypt_secret("x")


def test_compose_generates_secrets_once_into_its_volume_and_reads_them_back(prod, tmp_path, session):
    f = tmp_path / "secrets" / "repolens.env"
    s = prod(REPOLENS_JWT_SECRET=None, REPOLENS_SECRETS_FILE=str(f))
    assert config.secret_problems(s) == [] and f.exists()
    assert os.stat(f).st_mode & 0o777 == 0o600
    assert len(s.jwt_secret) >= 48 and s.jwt_secret != s.secret_key
    boot()
    again = prod()  # a restart, or a second API pod on the same volume
    assert (again.jwt_secret, again.secret_key) == (s.jwt_secret, s.secret_key)
    assert list(f.parent.iterdir()) == [f]  # no temporary files left behind
    explicit = prod(REPOLENS_JWT_SECRET=GOOD_JWT)  # a value set directly wins over the file
    assert explicit.jwt_secret == GOOD_JWT and explicit.secret_key == s.secret_key


@pytest.mark.parametrize("env", ["prod", "dev"])
def test_example_secrets_from_an_old_env_file_are_replaced_and_old_connections_stay_readable(prod, tmp_path, env):
    example = "change-me-to-a-long-random-string"  # what .env.example held up to 0.2.5
    old = security._derived_key(example).encrypt(b"gh-token").decode()
    f = tmp_path / "repolens.env"
    s = prod(REPOLENS_ENV=env, REPOLENS_JWT_SECRET=example, REPOLENS_SECRET_KEY="", REPOLENS_SECRETS_FILE=str(f))
    assert s.jwt_secret != example and len(s.jwt_secret) >= 48 and config.secret_problems(s) == []
    assert example not in f.read_text() and example not in repr(s)
    assert security.decrypt_secret(old) == "gh-token"
    new = security.encrypt_secret("x")
    assert Fernet(s.secret_key.encode()).decrypt(new.encode()) == b"x"  # written with the generated key
    assert prod().jwt_secret == s.jwt_secret  # the same after a restart
    prod(REPOLENS_SECRET_KEY_LEGACY_FALLBACK="false", REPOLENS_ENV="prod")
    with pytest.raises(InvalidToken):
        security.decrypt_secret(old)


def test_a_secret_you_chose_yourself_is_never_replaced(prod, tmp_path):
    s = prod(REPOLENS_JWT_SECRET="short-but-random-81Zp", REPOLENS_SECRETS_FILE=str(tmp_path / "s.env"))
    assert s.jwt_secret == "short-but-random-81Zp" and any("at least 32" in p for p in config.secret_problems(s))


def test_dev_without_a_secret_generates_one_instead_of_using_a_known_string(monkeypatch, tmp_path):
    monkeypatch.chdir(tmp_path)
    monkeypatch.delenv("REPOLENS_JWT_SECRET", raising=False)
    monkeypatch.delenv("REPOLENS_SECRETS_FILE", raising=False)
    monkeypatch.setenv("REPOLENS_ENV", "dev")
    config.get_settings.cache_clear()
    s = config.get_settings()
    assert (tmp_path / "data" / "secrets.env").exists() and len(s.jwt_secret) >= 48
    assert not s.jwt_secret.startswith("dev-insecure")


def test_dev_can_still_read_secrets_saved_under_the_old_built_in_secret(monkeypatch):
    old = security._derived_key(security.LEGACY_DEV_JWT_SECRET).encrypt(b"token").decode()
    config.get_settings.cache_clear()  # conftest: dev, with its own sign-in secret
    assert security.decrypt_secret(old) == "token"


def _compose(name: str) -> dict:
    class Loader(yaml.SafeLoader):
        pass

    Loader.add_multi_constructor(
        "!",
        lambda loader, suffix, node: (
            loader.construct_sequence(node) if isinstance(node, yaml.SequenceNode) else loader.construct_scalar(node)
        ),
    )
    return yaml.load((ROOT / name).read_text(), Loader=Loader)


@pytest.mark.skipif(not (ROOT / "docker-compose.yml").exists(), reason="compose files are not in the backend image")
def test_compose_runs_production_and_keeps_the_api_on_this_machine():
    for name in ("docker-compose.yml", "docker-compose.release.yml"):
        svc = _compose(name)["services"]
        api = svc["api"]
        assert api["environment"]["REPOLENS_ENV"] == "${REPOLENS_ENV:-prod}", name
        assert api["environment"]["REPOLENS_SECRETS_FILE"] == "/data/secrets/repolens.env", name
        assert "secrets:/data/secrets" in api["volumes"], name
        assert all(str(p).startswith("127.0.0.1:") for p in api.get("ports", [])), name  # not on every interface
        for other in ("jaeger",):
            if other in svc:
                assert all(str(p).startswith("127.0.0.1:") for p in svc[other]["ports"]), name
    tls = _compose("docker-compose.tls.yml")["services"]["api"]
    assert tls["ports"] == []  # behind Caddy the API trusts two proxy hops, so it must not be reachable directly
    assert "mkdir -p /data/repos /data/secrets" in (ROOT / "backend" / "Dockerfile").read_text()
    example = (ROOT / ".env.example").read_text()
    assert "REPOLENS_ENV=prod" in example and "change-me-to-a-long-random-string" not in example
