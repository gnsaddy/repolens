"""Each action of the agent is scored by file sensitivity, blast radius and reversibility, then allowed, sent to a
person for approval, or blocked."""

import pytest

from repolens.models import AgentDraft, AuditEvent, FixProposal
from repolens.services import action_risk as ar
from repolens.services import explorer as ex
from repolens.services import fixes
from repolens.services.policy import AGENT_ACTIONS
from tests.test_automations import ci, inbox, reviewed  # noqa: F401  (fixtures and helpers)
from tests.test_chat import make_user
from tests.test_fixes import _pending, confirmed, pr_flow  # noqa: F401  (fixtures and helpers)
from tests.test_personas import model  # noqa: F401  (fixture: a fake model)

FAKE_TOKEN = "ghp_" + "a1B2" * 9  # the shape of a GitHub token, not a real one


# ------------------------------------------------------------------------------------------------ the scorer
@pytest.mark.parametrize(
    ("path", "least"),
    [
        (".env", 1.0),
        ("deploy/id_ed25519", 1.0),
        ("certs/server.pem", 1.0),
        ("CLAUDE.md", 0.9),
        (".claude/settings.json", 0.9),
        (".github/workflows/release.yml", 0.9),
        ("src/auth/tokens.py", 0.8),
        ("docker-compose.yml", 0.5),
    ],
)
def test_sensitive_files_score_high(path, least):
    s, what = ar.file_sensitivity(path)
    assert s >= least and what


@pytest.mark.parametrize("path", ["src/user_profile.py", "docs/auth.md", "tests/test_auth.py"])
def test_ordinary_files_score_low(path):
    assert ar.file_sensitivity(path)[0] <= 0.1


def test_an_example_env_file_is_configuration_not_secrets():
    assert ar.file_sensitivity(".env.example")[0] == 0.5
    assert ar.assess("code.open", [".env.example"]).decision == "allow"


def test_reading_is_allowed_unless_it_opens_a_file_that_holds_secrets():
    assert ar.assess("code.search").decision == "allow"
    assert ar.assess("code.open", ["src/auth/tokens.py"]).decision == "allow"
    blocked = ar.assess("code.open", ["config/.env.production"])
    assert blocked.decision == "block" and "holds secrets" in blocked.reasons[0]


def test_an_action_that_is_not_listed_is_blocked():
    a = ar.assess("repository.delete")
    assert a.decision == "block" and a.score == 100 and "not an action" in a.reasons[0]


def test_every_listed_action_says_what_it_can_do():
    for name, kind in AGENT_ACTIONS.items():
        assert set(kind) >= {"writes", "reach", "undo"}, name
        assert 0 <= kind["reach"] <= 1 and 0 <= kind["undo"] <= 1


def test_a_note_inside_repolens_is_allowed_and_a_pull_request_comment_waits_for_an_admin():
    assert ar.assess("inbox.draft", text="Three pages are stale.").decision == "allow"
    assert ar.assess("wiki.proposal", ["docs/setup.md"], "New steps").decision == "allow"
    c = ar.assess("pull_request.comment", text="The loop never ends when the list is empty.")
    assert c.decision == "approve" and c.needs == "admin" and "outside RepoLens" in c.reasons[-1]


def test_text_that_holds_a_secret_is_blocked_whatever_the_action():
    for action in ("pull_request.comment", "pull_request.open", "wiki.proposal"):
        a = ar.assess(action, text=f"Use {FAKE_TOKEN} to call it.")
        assert a.decision == "block" and a.reasons[0] == "the text holds what looks like a secret"
    assert FAKE_TOKEN not in ar.explain(ar.assess("pull_request.comment", text=FAKE_TOKEN))


def test_blast_radius_grows_with_files_dependents_a_public_repository_and_mentions():
    base = ar.assess("pull_request.open", ["src/app.py"])
    wide = ar.assess("pull_request.open", [f"src/m{i}.py" for i in range(8)], public=True, dependents=30)
    assert wide.blast_radius > base.blast_radius and wide.score > base.score
    assert any("public" in r for r in wide.reasons) and any("30 place" in r for r in wide.reasons)
    loud = ar.assess("pull_request.comment", text=" ".join(f"@dev{i}" for i in range(8)))
    assert loud.blast_radius > ar.assess("pull_request.comment", text="hi").blast_radius
    assert any("mentions 8" in r for r in loud.reasons)


def test_a_sensitive_or_public_change_needs_an_admin_and_an_ordinary_one_a_member():
    assert ar.assess("pull_request.open", ["src/app.py"]).needs == "member"
    assert ar.assess("pull_request.open", ["src/auth/session.py"], public=True).needs == "admin"
    assert ar.assess("pull_request.open", [".github/workflows/ci.yml"]).needs == "admin"
    assert ar.assess("pull_request.open", [".env"]).decision == "block"


def test_the_same_input_always_gets_the_same_answer():
    args = ("pull_request.open", ["src/auth/session.py", "src/app.py"])
    assert ar.assess(*args, public=True, dependents=4) == ar.assess(*args, public=True, dependents=4)


# ------------------------------------------------------------------------------------------------ the explorer
def test_the_explorer_does_not_open_a_file_that_holds_secrets():
    replies = iter(
        [
            '{"tool": "open", "args": {"file": ".env"}, "why": "the keys"}',
            '{"tool": "open", "args": {"file": "src/app.py"}}',
            '{"tool": "done"}',
        ]
    )
    prompts: list[str] = []
    ran: list[str] = []

    def ask(p):
        prompts.append(p)
        return next(replies)

    def tool(a):
        ran.append(a.args["file"])
        return "found", [{"file": a.args["file"], "start_line": 1, "end_line": 2, "symbol": "x", "chunk_id": "c1"}]

    added, steps = ex.explore(ask, tool, "incident", [])
    assert ran == ["src/app.py"] and len(added) == 1
    assert steps[0]["blocked"] and steps[0]["found"] == 0 and "blocked" in ex.describe(steps)
    assert "not allowed" in prompts[1]


# ------------------------------------------------------------------------------------------------ the inbox
def test_each_draft_in_the_inbox_shows_its_risk(client, auth, ci, session, model):  # noqa: F811
    reviewed(client, auth, ci, session)
    (d,) = inbox(client, auth)
    assert d["risk"]["action"] == "pull_request.comment" and d["risk"]["decision"] == "approve"
    assert d["risk"]["needs"] == "admin" and 0 <= d["risk"]["score"] <= 100


def test_a_comment_edited_to_hold_a_secret_is_not_posted(client, auth, ci, session, model):  # noqa: F811
    reviewed(client, auth, ci, session)
    (d,) = inbox(client, auth)
    r = client.post(f"/api/automations/inbox/{d['id']}/approve", headers=auth, json={"body": f"Try {FAKE_TOKEN}"})
    assert r.status_code == 403 and "secret" in r.json()["detail"] and FAKE_TOKEN not in r.json()["detail"]
    assert not ci.get("posted")
    ev = session.query(AuditEvent).filter_by(action="agent.pull_request.comment", allowed=False).one()
    assert ev.detail["decision"] == "block" and FAKE_TOKEN not in str(ev.detail)


def test_the_service_refuses_a_blocked_comment_even_without_the_api(session):
    draft = AgentDraft(org_id="o", kind="pr_comment", body=f"key {FAKE_TOKEN}", meta={"repo": "a/b", "number": 1})
    session.add(draft)
    session.commit()
    from repolens.services import automations

    with pytest.raises(ValueError, match="Blocked"):
        automations.post_draft(session, draft, "u")
    assert draft.status == "new" and "Blocked" in draft.error


def test_a_review_run_notes_the_risk_of_its_comment(client, auth, ci, session, model):  # noqa: F811
    reviewed(client, auth, ci, session)
    from repolens.models import AgentRun

    run = session.query(AgentRun).filter_by(event="pr_review").one()
    assert any(line["what"].startswith("The review comment: Needs an admin") for line in run.detail["trace"])


# ------------------------------------------------------------------------------------------------ fixes
def test_a_fix_shows_its_risk_and_opening_it_is_audited(client, auth, confirmed, monkeypatch, pr_flow, session):  # noqa: F811
    f = _pending(client, auth, confirmed, monkeypatch)
    assert f["risk"]["action"] == "pull_request.open" and f["risk"]["decision"] == "approve"
    r = client.post(f"/api/fix-proposals/{f['id']}/decision", headers=auth, json={"decision": "approve"})
    assert r.status_code == 200, r.text
    ev = session.query(AuditEvent).filter_by(action="agent.pull_request.open").one()
    assert ev.allowed and ev.detail["decision"] == "approve" and ev.target == f["id"]


def test_a_member_cannot_open_a_fix_that_needs_an_admin(client, auth, confirmed, monkeypatch, pr_flow, session):  # noqa: F811
    f = _pending(client, auth, confirmed, monkeypatch)
    monkeypatch.setattr(
        fixes,
        "pull_request_risk",
        lambda db, row, public=None: ar.assess("pull_request.open", [".github/workflows/x.yml"]),
    )
    member = make_user(client, auth, "m@acme.io")
    r = client.post(f"/api/fix-proposals/{f['id']}/decision", headers=member, json={"decision": "approve"})
    assert r.status_code == 403 and r.json()["detail"].startswith("requires admin")
    assert not pr_flow["pulls"] and not pr_flow["refs"]
    assert session.get(FixProposal, f["id"]).status == "pending"
    ok = client.post(f"/api/fix-proposals/{f['id']}/decision", headers=auth, json={"decision": "approve"})
    assert ok.status_code == 200, ok.text
    events = session.query(AuditEvent).filter_by(action="agent.pull_request.open").all()
    assert [e.allowed for e in events] == [False, True]


def test_a_fix_whose_change_adds_a_secret_is_blocked(client, auth, confirmed, monkeypatch, pr_flow, session):  # noqa: F811
    f = _pending(client, auth, confirmed, monkeypatch)
    row = session.get(FixProposal, f["id"])
    row.diff = row.diff + f"\n+API_KEY = '{FAKE_TOKEN}'\n"
    session.commit()
    r = client.post(f"/api/fix-proposals/{f['id']}/decision", headers=auth, json={"decision": "approve"})
    assert r.status_code == 403 and r.json()["detail"].startswith("Blocked") and not pr_flow["pulls"]
