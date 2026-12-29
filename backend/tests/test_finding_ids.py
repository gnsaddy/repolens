"""Review findings keep the same id from one push to the next, so a new review says what is new and what was fixed."""

import copy

from repolens.models import AgentDraft, PersonaRun
from repolens.services import automations as svc
from repolens.services.personas import finding_id, name_findings
from tests.test_automations import ci, index_it, turn_on_pr  # noqa: F401  (fixtures and helpers)
from tests.test_personas import SECURITY, model  # noqa: F401

SQL = SECURITY["findings"][0]
DISCOUNT = {
    "title": "A discount can make the total negative",
    "severity": "medium",
    "file": "app/auth.py",
    "evidence": "return sum(items) - discount",
    "explanation": "Nothing stops a discount larger than the items.",
    "suggestion": "Clamp the total at zero.",
}


def test_an_id_ignores_spacing_and_line_numbers_but_not_who_or_where():
    a = finding_id("security-auditor", "app/auth.py", "return  sum(items)\n   - discount")
    assert a == finding_id("security-auditor", "app/auth.py", "return sum(items) - discount")
    assert a != finding_id("developer", "app/auth.py", "return sum(items) - discount")
    assert a != finding_id("security-auditor", "app/other.py", "return sum(items) - discount")
    assert len(a) == 12


def test_two_findings_that_quote_the_same_code_get_different_ids():
    fs = name_findings("developer", [{"file": "a.py", "evidence": "x = 1"}, {"file": "a.py", "evidence": "x  = 1"}])
    assert fs[1]["id"] == fs[0]["id"] + "-2"


def push(ci, session, sha, findings, model):  # noqa: F811
    model.reply = {"summary": "Looked at the lookup.", "findings": copy.deepcopy(findings)}
    ci["head"] = sha or "abc123def4567890"
    assert len(ci["send_pr"](action="synchronize" if sha else "opened", sha=sha or "abc123def4567890")["review"]) == 1
    session.expire_all()
    return session.query(AgentDraft).order_by(AgentDraft.created_at.desc()).first()


def post(client, auth, draft, **body):
    r = client.post(f"/api/automations/inbox/{draft.id}/approve", headers=auth, json=body)
    assert r.status_code == 200, r.text


def test_a_new_push_shows_what_is_new_still_open_and_fixed(client, auth, ci, session, model):  # noqa: F811
    index_it(session, ci["repo"]["id"])
    turn_on_pr(client, auth, daily_limit=50, re_review=True)
    first = push(ci, session, None, [SQL], model)
    assert "Compared with the last review" not in first.body and "since" not in first.meta
    sql_ids = {f["id"] for r in session.query(PersonaRun).all() for f in r.findings}
    assert len(sql_ids) == 2  # one per reviewer: the id includes who found it
    assert all(i in first.body for i in sql_ids)

    post(client, auth, first)

    # The SQL finding comes back with other words; the discount finding is new.
    reworded = {**SQL, "title": "Query built from user input", "explanation": "Same problem, said another way."}
    second = push(ci, session, "2" * 16, [reworded, DISCOUNT], model)
    assert "Compared with the last review, at `abc123d`" in second.body
    assert "Still open from the last review (1)" in second.body
    assert "Query built from user input" in second.body and "Same problem, said another way." not in second.body
    assert "A discount can make the total negative" in second.body and "· new" in second.body
    assert second.meta["since"] == "abc123def4567890"
    assert second.meta["changes"] == {"new": 2, "still_open": 2, "gone": 0}

    post(client, auth, second)

    # The SQL finding is gone and the file was read again: it is listed as fixed.
    third = push(ci, session, "3" * 16, [DISCOUNT], model)
    assert "#### Fixed since `2222222`" in third.body
    fixed = third.body.split("#### Fixed since")[1]
    assert "Query built from user input" in fixed and all(i in fixed for i in sql_ids)
    assert third.meta["changes"] == {"new": 0, "still_open": 2, "gone": 2}
    assert session.query(AgentDraft).count() == 3  # each push leaves its own draft


def test_a_finding_that_was_never_posted_is_told_in_full_again(client, auth, ci, session, model):  # noqa: F811
    index_it(session, ci["repo"]["id"])
    turn_on_pr(client, auth, daily_limit=50, re_review=True)
    first = push(ci, session, None, [SQL], model)
    second = push(ci, session, "2" * 16, [SQL], model)  # the first draft is still waiting in the inbox
    assert "Still open" not in second.body and "Compared with" not in second.body
    assert SQL["explanation"] in second.body and "changes" not in second.meta

    post(client, auth, first, body="Only this remark, the findings were cut.")
    third = push(ci, session, "3" * 16, [SQL], model)
    assert "Still open" not in third.body and SQL["explanation"] in third.body
    assert third.meta["changes"] == {"new": 2, "still_open": 0, "gone": 0}


def test_a_finding_in_a_file_that_was_not_read_is_not_called_fixed():
    row = PersonaRun(persona="developer", summary="ok", findings=[], model="m")
    detail = {
        "files": ["app/auth.py"],
        "unread": {},
        "skipped": [],
        "reviews": [{"persona": "developer", "status": "done"}],
    }
    previous = {
        "head": "1234567890",
        "findings": {
            "aaa": {"persona": "developer", "title": "Old in read file", "file": "app/auth.py"},
            "bbb": {"persona": "developer", "title": "Old in unread file", "file": "app/big.py"},
            "ccc": {"persona": "security-auditor", "title": "From a reviewer that did not run", "file": "app/auth.py"},
        },
    }
    body = svc.compose_review_comment([row], 7, "abcdef0", detail, previous)
    fixed = body.split("#### Fixed since `1234567`")[1]
    assert "Old in read file" in fixed and "Old in unread file" not in fixed and "did not run" not in fixed
    assert "1 earlier finding(s) are in files this review did not read" in body


def test_a_finding_in_a_removed_file_is_fixed():
    row = PersonaRun(persona="developer", summary="ok", findings=[], model="m")
    detail = {
        "files": ["app/auth.py"],
        "unread": {"it was removed": 1},
        "skipped": [{"file": "app/old.py", "why": "it was removed"}],
        "reviews": [{"persona": "developer", "status": "done"}],
    }
    previous = {"head": "1234567", "findings": {"aaa": {"persona": "developer", "title": "Gone", "file": "app/old.py"}}}
    assert "Gone" in svc.compose_review_comment([row], 7, "abcdef0", detail, previous).split("Fixed since")[1]


def test_reviews_saved_before_ids_existed_still_compare():
    row = PersonaRun(persona="developer", summary="ok", findings=[{k: v for k, v in DISCOUNT.items()}], model="m")
    key = svc.finding_key("developer", row.findings[0])
    assert key == finding_id("developer", "app/auth.py", DISCOUNT["evidence"])
    assert svc.finding_index([row]) == {
        key: {"persona": "developer", "title": DISCOUNT["title"], "file": "app/auth.py", "severity": "medium"}
    }
