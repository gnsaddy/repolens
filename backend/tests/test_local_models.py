"""Models on your own hardware: no key needed, no other key ever sent to them, and an operator's say in production."""

import json

import httpx
import pytest

from repolens.config import get_settings
from repolens.models import LLMSetting
from repolens.services import llm, llm_router
from repolens.services.jira import JiraError
from repolens.services.llm import LLMConfig
from repolens.services.local_models import PROBE_MIN_TOKENS, is_local_url, keyless, probe_prompt, validate_model_url

URL = "http://localhost:11434/v1"
CLOUD_KEY = "sk-cloud-0123456789abcdefghijklmnop"


@pytest.fixture
def server(monkeypatch):
    """A fake local model server. It records each request; `window` is how many tokens it admits to reading."""
    state = type("S", (), {"requests": [], "window": 32_000, "fail": None})()

    def handle(r: httpx.Request) -> httpx.Response:
        state.requests.append(r)
        if state.fail:
            raise state.fail
        if r.url.path.endswith("/models"):
            return httpx.Response(200, json={"data": [{"id": "gemma3:4b"}, {"id": "qwen3:8b"}]})
        prompt = json.loads(r.content)["messages"][1]["content"]
        read = min(len(prompt.split()) * 2 + 20, state.window)
        return httpx.Response(200, json={"choices": [{"message": {"content": "OK"}}], "usage": {"prompt_tokens": read}})

    monkeypatch.setattr(llm, "_openai_transport", httpx.MockTransport(handle))
    monkeypatch.setattr(llm, "_models_transport", httpx.MockTransport(handle))
    return state


@pytest.fixture
def server_key(monkeypatch):
    monkeypatch.setenv("REPOLENS_LLM_API_KEY", "sk-server-env-0123456789abcdefghij")
    get_settings.cache_clear()
    yield
    get_settings.cache_clear()


def check(client, auth, **kw):
    return client.post("/api/settings/llm/check", headers=auth, json={"provider": "openai", "base_url": URL, **kw})


def sent_keys(server):
    return [r.headers.get("authorization") for r in server.requests]


@pytest.mark.parametrize(
    "url",
    [URL, "http://127.0.0.1:1234/v1", "http://[::1]:8000", "http://host.docker.internal:11434/v1", "http://ollama:11434",
     "http://192.168.1.20:8000/v1", "http://10.0.0.5/v1", "http://gpu-box.local:8000/v1"],
)  # fmt: skip
def test_addresses_on_this_machine_or_a_private_network_are_local(url):
    assert is_local_url(url)


@pytest.mark.parametrize("url", ["https://api.openai.com/v1", "http://8.8.8.8/v1", "http://169.254.169.254/", ""])
def test_public_and_metadata_addresses_are_not_local(url):
    assert not is_local_url(url)
    assert not keyless("openai", url)


def test_only_the_openai_compatible_provider_may_go_without_a_key():
    assert keyless("openai", URL) and not keyless("anthropic", URL) and not keyless("gemini", URL)


def test_a_local_server_is_listed_tested_and_saved_without_a_key(client, auth, server, session):
    listed = check(client, auth).json()
    assert listed["ok"] is True and [m["id"] for m in listed["models"]] == ["gemma3:4b", "qwen3:8b"]
    tested = check(client, auth, model="gemma3:4b").json()
    assert tested["ok"] is True and "warning" not in tested
    r = client.put(
        "/api/settings/llm", headers=auth, json={"provider": "openai", "model": "gemma3:4b", "base_url": URL}
    )
    assert r.status_code == 200, r.text
    assert r.json()["local"] is True and r.json()["has_key"] is False and r.json()["offline"] is False
    assert client.post("/api/settings/llm/test", headers=auth).json()["ok"] is True
    assert set(sent_keys(server)) == {None}  # no Authorization header at all
    assert session.query(LLMSetting).one().api_key_encrypted == ""


def test_a_cut_prompt_is_reported_when_a_local_model_is_tested(client, auth, server):
    server.window = 4096
    tested = check(client, auth, model="gemma3:4b").json()
    assert tested["ok"] is True
    assert "read only 4,096 tokens" in tested["warning"] and "OLLAMA_CONTEXT_LENGTH" in tested["warning"]


def test_the_probe_is_different_every_time_so_a_cache_cannot_hide_a_cut():
    a, b = probe_prompt(), probe_prompt()
    assert a != b and len(a.split()) > PROBE_MIN_TOKENS / 2


def test_a_saved_cloud_key_never_follows_to_a_local_server(client, auth, server, session):
    client.put(
        "/api/settings/llm", headers=auth, json={"provider": "anthropic", "model": "claude-x", "api_key": CLOUD_KEY}
    )
    assert check(client, auth).json()["ok"] is True
    r = client.put("/api/settings/llm", headers=auth, json={"provider": "openai", "model": "gemma3", "base_url": URL})
    assert r.status_code == 200 and r.json()["has_key"] is False
    client.post("/api/settings/llm/test", headers=auth)
    assert set(sent_keys(server)) == {None}


def test_the_server_environment_key_is_not_sent_to_a_local_address_an_admin_typed(client, auth, server, server_key):
    assert check(client, auth, model="gemma3").json()["ok"] is True
    client.put("/api/settings/llm", headers=auth, json={"provider": "openai", "model": "gemma3", "base_url": URL})
    client.post("/api/settings/llm/test", headers=auth)
    assert set(sent_keys(server)) == {None}


def test_a_key_typed_for_a_local_server_is_used_and_kept(client, auth, server):
    body = {"provider": "openai", "model": "gemma3", "base_url": URL, "api_key": "local-secret-123456"}
    assert client.put("/api/settings/llm", headers=auth, json=body).json()["has_key"] is True
    again = client.put("/api/settings/llm", headers=auth, json={**body, "api_key": "", "model": "qwen3"})
    assert again.json()["has_key"] is True
    client.post("/api/settings/llm/test", headers=auth)
    assert sent_keys(server)[-1] == "Bearer local-secret-123456"


def test_routing_accepts_a_local_provider_without_a_key_and_prefers_it_as_free(client, auth, server, session):
    r = client.post(
        "/api/settings/models/connections",
        headers=auth,
        json={"provider": "openai", "base_url": URL, "models": [{"model": "gemma3:4b", "tier": "light"}]},
    )
    assert r.status_code == 201, r.text
    view = r.json()
    assert view["active"] == 1 and view["connections"][0]["local"] is True
    assert view["connections"][0]["has_key"] is False
    assert set(sent_keys(server)) == {None} and server.requests  # it was tested before it was saved
    local = llm_router.Route(LLMConfig("openai", "gemma3", URL, "", "org"), "light")
    hosted = llm_router.Route(LLMConfig("openai", "mini", "https://api.openai.com/v1", "k", "org"), "light")
    assert llm_router.decide([hosted, local], llm_router.Task("librarian")).chain[0] is local


def test_a_model_that_does_not_answer_is_not_saved(client, auth, server):
    server.fail = httpx.ConnectError("refused")
    r = client.post(
        "/api/settings/models/connections",
        headers=auth,
        json={"provider": "openai", "base_url": URL, "models": [{"model": "gemma3", "tier": "light"}]},
    )
    assert r.status_code == 400 and "Could not connect" in r.json()["detail"]


def test_adding_a_second_provider_keeps_a_keyless_single_model(client, auth, server):
    client.put("/api/settings/llm", headers=auth, json={"provider": "openai", "model": "gemma3", "base_url": URL})
    r = client.post(
        "/api/settings/models/connections",
        headers=auth,
        json={"provider": "openai", "base_url": "http://localhost:1234/v1", "models": [{"model": "other"}]},
    )
    assert r.status_code == 201, r.text
    assert sorted(m["model"] for c in r.json()["connections"] for m in c["models"]) == ["gemma3", "other"]


def test_a_stopped_server_and_a_slow_model_say_what_to_do(client, auth, server):
    server.fail = httpx.ConnectError("refused")
    err = check(client, auth).json()["error"]
    assert "Could not connect to the model server at localhost:11434" in err and "host.docker.internal" in err
    server.fail = httpx.ReadTimeout("slow")
    err = check(client, auth, model="gemma3").json()["error"]
    assert "timed out after 600 seconds" in err and "REPOLENS_LOCAL_MODEL_TIMEOUT_S" in err


def test_hosted_services_still_need_a_key(client, auth):
    r = check(client, auth, base_url="https://llm.example.com/v1").json()
    assert r == {"ok": False, "error": "Paste an API key first"}
    saved = client.put(
        "/api/settings/llm",
        headers=auth,
        json={"provider": "openai", "model": "m", "base_url": "https://llm.example.com/v1"},
    )
    assert saved.status_code == 400


@pytest.fixture
def production(monkeypatch):
    def set_hosts(hosts: str = ""):
        monkeypatch.setattr(get_settings(), "env", "prod")
        monkeypatch.setattr(get_settings(), "local_model_hosts", hosts)

    return set_hosts


@pytest.mark.parametrize("url", [URL, "http://192.168.1.20:8000/v1", "https://127.0.0.1/v1", "http://localhost:9/v1"])
def test_in_production_a_local_address_is_refused_unless_the_operator_allows_it(production, url):
    production()
    with pytest.raises(JiraError) as e:
        validate_model_url(url)
    assert "Base URL" in str(e.value) and "Jira" not in str(e.value)


def test_the_allow_list_is_exact_about_host_and_port(production):
    production("localhost:11434, 192.168.1.20:8000, 169.254.169.254:80")
    assert validate_model_url(URL + "/") == URL
    assert validate_model_url("http://192.168.1.20:8000/v1")
    for url in ("http://localhost:11435/v1", "http://192.168.1.21:8000/v1", "http://169.254.169.254/latest"):
        with pytest.raises(JiraError):
            validate_model_url(url)
    with pytest.raises(JiraError, match="REPOLENS_LOCAL_MODEL_HOSTS"):
        validate_model_url("http://localhost:1234/v1")
