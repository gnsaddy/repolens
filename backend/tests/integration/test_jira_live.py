"""The Jira client and the app's Jira connection against a real sandbox site. Read only.

Needs REPOLENS_IT_JIRA_URL (https://<site>.atlassian.net or a Data Center URL), REPOLENS_IT_JIRA_TOKEN,
REPOLENS_IT_JIRA_ISSUE (a key such as SANDBOX-1), and for Jira Cloud REPOLENS_IT_JIRA_EMAIL.
REPOLENS_IT_JIRA_DEPLOYMENT is cloud (the default) or datacenter."""

import os

import pytest

from repolens.services.jira import JiraClient, JiraError
from tests.integration.conftest import need


@pytest.fixture
def jira():  # type: ignore[no-untyped-def]
    env = need("REPOLENS_IT_JIRA_URL", "REPOLENS_IT_JIRA_TOKEN", "REPOLENS_IT_JIRA_ISSUE")
    deployment = os.environ.get("REPOLENS_IT_JIRA_DEPLOYMENT", "cloud")
    email = need("REPOLENS_IT_JIRA_EMAIL")["REPOLENS_IT_JIRA_EMAIL"] if deployment == "cloud" else ""
    client = JiraClient(env["REPOLENS_IT_JIRA_URL"], deployment, env["REPOLENS_IT_JIRA_TOKEN"], email)
    return client, env, deployment, email


def test_the_account_and_an_issue_can_be_read(jira):
    client, env, _, _ = jira
    assert client.myself()
    issue = client.get_issue(env["REPOLENS_IT_JIRA_ISSUE"])
    assert issue.key == env["REPOLENS_IT_JIRA_ISSUE"] and issue.summary


def test_a_search_finds_the_sandbox_issue(jira):
    client, env, _, _ = jira
    project = env["REPOLENS_IT_JIRA_ISSUE"].split("-")[0]
    found = client.search(f"project = {project} ORDER BY created DESC", limit=50)
    assert any(i.key == env["REPOLENS_IT_JIRA_ISSUE"] for i in found)


def test_a_wrong_token_is_refused(jira):
    _, env, deployment, email = jira
    with pytest.raises(JiraError):
        JiraClient(env["REPOLENS_IT_JIRA_URL"], deployment, "not-a-real-token", email).myself()


def test_the_app_checks_and_saves_the_connection(client, auth, jira):
    _, env, deployment, email = jira
    body = {
        "base_url": env["REPOLENS_IT_JIRA_URL"],
        "deployment": deployment,
        "email": email,
        "token": env["REPOLENS_IT_JIRA_TOKEN"],
    }
    r = client.post("/api/jira/check", headers=auth, json=body)
    assert r.status_code == 200 and r.json()["ok"], r.text
    assert client.put("/api/jira/connection", headers=auth, json=body).status_code == 200
    t = client.post("/api/jira/test", headers=auth)
    assert t.status_code == 200 and t.json()["ok"], t.text
