"""A saved model key goes only to the server it was saved for. Every host here is made up and nothing leaves the
test: a fake transport records which server each request would reach and what it carried."""

import httpx
import pytest

from repolens.config import get_settings
from repolens.models import GithubConnection, LLMConnection, LLMSetting, Organization
from repolens.security import encrypt_secret
from repolens.services import llm

SAVED = "sk-saved-0123456789abcdefghij"
SERVER = "sk-server-env-0123456789abcdefghij"
A, B = "https://a.example.com/v1", "https://b.example.com/v1"


@pytest.fixture
def wire(monkeypatch):
    sent: list[tuple[str, str]] = []  # (host, every credential header of the request)

    def handle(r: httpx.Request) -> httpx.Response:
        sent.append(
            (r.url.host, " ".join(r.headers.get(h, "") for h in ("authorization", "x-api-key", "x-goog-api-key")))
        )
        if r.url.path.endswith("/models"):
            return httpx.Response(200, json={"data": [{"id": "m"}], "models": []})
        return httpx.Response(200, json={"choices": [{"message": {"content": "OK"}}], "usage": {"prompt_tokens": 5}})

    monkeypatch.setattr(llm, "_openai_transport", httpx.MockTransport(handle))
    monkeypatch.setattr(llm, "_models_transport", httpx.MockTransport(handle))
    return sent


@pytest.fixture
def server_env(monkeypatch):
    def set_env(provider: str = "heuristic", base_url: str = ""):
        monkeypatch.setenv("REPOLENS_LLM_API_KEY", SERVER)
        monkeypatch.setenv("REPOLENS_LLM_PROVIDER", provider)
        if base_url:
            monkeypatch.setenv("REPOLENS_LLM_BASE_URL", base_url)
        get_settings.cache_clear()

    yield set_env
    get_settings.cache_clear()


def save(client, auth, provider="openai", base_url="", api_key="", model="m"):
    body = {"provider": provider, "model": model, "base_url": base_url, "api_key": api_key}
    return client.put("/api/settings/llm", headers=auth, json=body)


def check(client, auth, provider="openai", base_url="", api_key="", model=""):
    body = {"provider": provider, "base_url": base_url, "api_key": api_key, "model": model}
    return client.post("/api/settings/llm/check", headers=auth, json=body).json()


def keys_seen_by(wire, host: str) -> str:
    return " ".join(creds for h, creds in wire if h == host)


@pytest.mark.parametrize("new_url", [B, "http://a.example.com/v1", "https://a.example.com:8443/v1", ""])
def test_a_saved_key_does_not_follow_to_another_address(client, auth, session, wire, new_url):
    assert save(client, auth, base_url=A, api_key=SAVED).status_code == 200
    r = save(client, auth, base_url=new_url)
    assert r.status_code == 400 and "different server" in r.json()["detail"]
    row = session.query(LLMSetting).one()  # nothing changed: the key and its address stay together
    assert row.base_url == A and row.api_key_encrypted
    assert client.post("/api/settings/llm/test", headers=auth).json()["ok"] is True
    assert [h for h, _ in wire] == ["a.example.com"] and SAVED in keys_seen_by(wire, "a.example.com")


def test_a_new_address_works_with_its_own_key(client, auth, wire):
    save(client, auth, base_url=A, api_key=SAVED)
    assert save(client, auth, base_url=B, api_key="sk-for-b-0123456789").status_code == 200
    client.post("/api/settings/llm/test", headers=auth)
    assert SAVED not in keys_seen_by(wire, "b.example.com") and "sk-for-b" in keys_seen_by(wire, "b.example.com")


@pytest.mark.parametrize("url", [A, A + "/", "https://A.example.com:443/other/path"])
def test_the_same_server_keeps_the_saved_key(client, auth, wire, url):
    save(client, auth, base_url=A, api_key=SAVED)
    r = save(client, auth, base_url=url, model="another")
    assert r.status_code == 200 and r.json()["has_key"] is True
    client.post("/api/settings/llm/test", headers=auth)
    assert SAVED in keys_seen_by(wire, "a.example.com")


@pytest.mark.parametrize("old,new", [("anthropic", "openai"), ("anthropic", "gemini"), ("gemini", "anthropic")])
def test_a_saved_key_does_not_follow_to_another_provider(client, auth, old, new):
    assert save(client, auth, provider=old, api_key=SAVED).status_code == 200
    r = save(client, auth, provider=new)
    assert r.status_code == 400 and "different server" in r.json()["detail"]


@pytest.mark.parametrize("base_url", [B, ""])
def test_testing_an_address_before_saving_never_sends_the_saved_key_elsewhere(client, auth, wire, base_url):
    save(client, auth, base_url=A, api_key=SAVED)
    for model in ("", "m"):
        assert check(client, auth, base_url=base_url, model=model) == {"ok": False, "error": "Paste an API key first"}
    assert wire == []
    assert check(client, auth, base_url=A)["ok"] is True and SAVED in keys_seen_by(wire, "a.example.com")


def test_the_server_key_is_not_sent_to_a_hosted_address_an_admin_typed(client, auth, wire, server_env):
    server_env()
    r = save(client, auth, base_url=B)
    assert r.status_code == 400
    assert check(client, auth, base_url=B)["ok"] is False
    assert wire == []


@pytest.mark.parametrize("provider", ["anthropic", "gemini", "openai"])
def test_a_server_key_with_no_provider_set_still_works_at_the_official_services(client, auth, server_env, provider):
    server_env()
    r = save(client, auth, provider=provider)
    assert r.status_code == 200 and r.json()["has_key"] is True


def test_a_server_key_set_for_one_provider_is_not_sent_to_another(client, auth, wire, server_env):
    server_env("anthropic")
    assert save(client, auth, provider="anthropic").json()["has_key"] is True
    assert save(client, auth, provider="gemini").status_code == 400
    assert check(client, auth, provider="gemini")["ok"] is False
    assert wire == []


def test_the_operators_own_gateway_keeps_receiving_the_server_key(client, auth, wire, server_env):
    server_env("openai", A)
    for url in ("", A, "https://a.example.com/v2"):
        assert save(client, auth, base_url=url).json()["has_key"] is True
    client.post("/api/settings/llm/test", headers=auth)
    assert SERVER in keys_seen_by(wire, "a.example.com")
    assert save(client, auth, base_url=B).status_code == 400


def test_a_setting_saved_without_a_key_does_not_pick_up_the_server_key_elsewhere(
    client, auth, session, wire, server_env
):
    """A row written by an older version (or by hand) can name an address with no key of its own."""
    save(client, auth, base_url=A, api_key=SAVED)
    row = session.query(LLMSetting).one()
    row.base_url, row.api_key_encrypted = B, ""
    session.commit()
    server_env()
    client.post("/api/settings/llm/test", headers=auth)
    assert SERVER not in keys_seen_by(wire, "b.example.com")


@pytest.mark.parametrize("api_key", ["", SAVED])
def test_github_models_goes_only_to_github(client, auth, session, wire, api_key):
    org = session.query(Organization).one().id
    session.add(GithubConnection(org_id=org, token_encrypted=encrypt_secret("ghp_" + "t" * 36)))
    session.commit()
    r = save(client, auth, provider="github-models", base_url=B, api_key=api_key, model="openai/gpt-4.1")
    assert r.status_code == 200, r.text
    client.post("/api/settings/llm/test", headers=auth)
    assert [h for h, _ in wire] == ["models.github.ai"]


def test_keeping_the_single_model_in_the_list_keeps_its_key_at_its_own_address(client, auth, session, wire, server_env):
    server_env("heuristic", A)
    assert save(client, auth, api_key=SAVED).status_code == 200  # no address typed: the operator's one is used
    r = client.post(
        "/api/settings/models/connections",
        headers=auth,
        json={"provider": "openai", "base_url": B, "api_key": "sk-for-b-0123456789", "models": [{"model": "other"}]},
    )
    assert r.status_code == 201, r.text
    assert {c.base_url for c in session.query(LLMConnection)} == {A, B}


def test_a_key_in_the_model_list_is_found_for_the_blank_default_address_only(client, auth, wire):
    saved = client.post(
        "/api/settings/models/connections",
        headers=auth,
        json={"provider": "openai", "api_key": SAVED, "models": [{"model": "m"}]},
    )
    assert saved.status_code == 201, saved.text
    wire.clear()
    assert check(client, auth, base_url=B) == {"ok": False, "error": "Paste an API key first"}
    assert check(client, auth)["ok"] is True
    assert [h for h, _ in wire] == ["api.openai.com"] and SAVED in wire[0][1]


def test_the_anthropic_library_cannot_add_its_own_key_for_another_address(monkeypatch):
    """With no key given, the library reads ANTHROPIC_API_KEY from the environment and would send it there."""
    import anthropic

    def never(**kwargs):
        raise AssertionError("a client must not be built for this address without a key")

    monkeypatch.setenv("ANTHROPIC_API_KEY", "sk-ant-from-the-environment-0123456789")
    monkeypatch.setattr(anthropic, "Anthropic", never)
    with pytest.raises(RuntimeError, match="Save an API key first"):
        llm._anthropic_call("sys", "hi", 10, llm.LLMConfig("anthropic", "claude-x", B, "", "org"))
