"""A RepoLens that is really running, for example the manifests in deploy/k8s applied to a kind cluster (see the
integration workflow). Needs REPOLENS_IT_BASE_URL, the address the web container is served at (a port-forward is fine).

It signs up a throwaway workspace, so point it only at a test install."""

import time
import uuid

import httpx
import pytest

from tests.integration.conftest import need

HEADERS = ("content-security-policy", "x-frame-options", "x-content-type-options", "referrer-policy")


@pytest.fixture
def web():  # type: ignore[no-untyped-def]
    base = need("REPOLENS_IT_BASE_URL")["REPOLENS_IT_BASE_URL"].rstrip("/")
    with httpx.Client(base_url=base, timeout=30, follow_redirects=False) as c:
        yield c


def test_the_web_container_and_the_api_behind_it_answer(web):
    assert web.get("/healthz").status_code == 200
    assert web.get("/api/repositories").status_code == 401  # the API is reached, and asks who is calling


@pytest.mark.parametrize("path", ["/", "/investigations"])
def test_pages_carry_the_security_headers(web, path):
    r = web.get(path)
    assert r.status_code == 200
    missing = [h for h in HEADERS if h not in r.headers]
    assert not missing, f"{path} has no {missing}"


def test_sign_up_add_a_repository_and_index_it(web):
    email = f"it-{uuid.uuid4().hex[:8]}@example.com"
    r = web.post(
        "/api/auth/register", json={"email": email, "password": "correct-horse-1", "organization": "Integration"}
    )
    if r.status_code in (403, 404):
        pytest.skip("sign-up is closed on this install")
    assert r.status_code == 201, r.text
    auth = {"Authorization": f"Bearer {r.json()['access_token']}"}
    url = need("REPOLENS_IT_GIT_URL")["REPOLENS_IT_GIT_URL"]  # a small public repository, e.g. the sandbox one
    made = web.post("/api/repositories", headers=auth, json={"name": "it", "source": "git", "url": url})
    assert made.status_code == 201, made.text
    rid = made.json()["id"]
    status = ""
    for _ in range(90):  # indexing runs in the background workers
        repo = next(x for x in web.get("/api/repositories", headers=auth).json() if x["id"] == rid)
        status = repo["status"]
        if status in ("ready", "error"):
            break
        time.sleep(2)
    assert status == "ready", repo
    hits = web.get("/api/search", headers=auth, params={"q": "README"})
    assert hits.status_code == 200
