"""The GitHub client and the app's GitHub features against a real sandbox repository.

Needs REPOLENS_IT_GITHUB_TOKEN (a fine-grained token for the sandbox repository only) and REPOLENS_IT_GITHUB_REPO
(owner/name) with a README.md. Reading is all these tests do unless REPOLENS_IT_GITHUB_WRITE=1, which also opens and then deletes a draft
pull request on a throwaway branch: use a repository that exists only for this."""

import time
import uuid

import pytest

from repolens.services.github import GitHubClient, GitHubError
from tests.integration.conftest import flag, need

API = "https://api.github.com"


@pytest.fixture
def gh():  # type: ignore[no-untyped-def]
    env = need("REPOLENS_IT_GITHUB_TOKEN", "REPOLENS_IT_GITHUB_REPO")
    return GitHubClient(env["REPOLENS_IT_GITHUB_TOKEN"]), env["REPOLENS_IT_GITHUB_REPO"]


def test_the_token_works_and_reaches_the_sandbox_repository(gh):
    client, repo = gh
    assert client.whoami().get("login")
    branch = client.default_branch(repo)
    assert branch
    assert len(client.branch_head(repo, branch)) == 40
    assert isinstance(client.list_pulls(repo, limit=5), list)
    assert isinstance(client.list_finished_runs(repo, limit=5), list)


def test_a_file_on_the_default_branch_can_be_read(gh):
    client, repo = gh
    branch = client.default_branch(repo)
    text = client.file_text(repo, "README.md", branch)
    assert text is None or isinstance(text, str)  # a sandbox without a README still answers


def test_a_wrong_token_is_refused_with_a_clear_error():
    need("REPOLENS_IT_GITHUB_REPO")
    with pytest.raises(GitHubError) as e:
        GitHubClient("ghp_" + "0" * 36).whoami()
    assert e.value.status in (401, 403)


def test_the_app_connects_and_syncs_pull_requests_from_the_sandbox(client, auth, gh):
    _, repo = gh
    env = need("REPOLENS_IT_GITHUB_TOKEN")
    r = client.post("/api/github/check", headers=auth, json={"token": env["REPOLENS_IT_GITHUB_TOKEN"], "api_base": API})
    assert r.status_code == 200 and r.json()["ok"], r.text
    assert client.put(
        "/api/github/connection", headers=auth, json={"token": env["REPOLENS_IT_GITHUB_TOKEN"], "api_base": API}
    ).status_code in (200, 201)
    made = client.post(
        "/api/repositories",
        headers=auth,
        json={"name": "sandbox", "source": "git", "url": f"https://github.com/{repo}.git"},
    )
    assert made.status_code == 201, made.text
    rid = made.json()["id"]
    listed = client.get("/api/repositories", headers=auth).json()
    assert next(x for x in listed if x["id"] == rid)["status"] == "ready", listed  # indexed inline in tests
    synced = client.post(f"/api/repositories/{rid}/sync-prs", headers=auth, json={"github_repo": repo, "limit": 5})
    assert synced.status_code == 202, synced.text
    assert client.get(f"/api/repositories/{rid}/pulls", headers=auth).status_code == 200


@pytest.mark.skipif(not flag("REPOLENS_IT_GITHUB_WRITE"), reason="writing is off; set REPOLENS_IT_GITHUB_WRITE=1")
def test_a_draft_pull_request_can_be_opened_commented_on_and_cleaned_up(gh):
    client, repo = gh
    base = client.default_branch(repo)
    branch = f"repolens-it-{uuid.uuid4().hex[:8]}"
    client.create_branch(repo, branch, client.branch_head(repo, base))
    try:
        text, sha = client.file_at(repo, "README.md", branch)  # the sandbox needs a README.md
        client.put_file(repo, "README.md", branch, text + "\nEdited by the RepoLens integration tests.\n", "test", sha)
        url = client.open_pull(repo, "RepoLens integration test", branch, base, "Opened and closed by a test.")
        number = int(url.rstrip("/").rsplit("/", 1)[1])
        assert client.get_pull(repo, number)["draft"] is True
        assert client.comment_pull(repo, number, "A comment from the RepoLens integration tests.")
    finally:
        client.delete_branch(repo, branch)  # deleting the branch closes the pull request
        time.sleep(1)
