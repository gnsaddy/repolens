"""Failed CI runs are found by asking GitHub, with no webhook, and investigated once."""

from datetime import UTC, datetime, timedelta

from repolens.models import AgentDraft, AgentRule, AgentRun, Investigation
from repolens.services import merge_watch
from tests.test_automations import ci, turn_on  # noqa: F401  (fixture: a mock GitHub)


def failed(run_id=501, at: datetime | None = None, conclusion="failure", branch="main", attempt=1, **more):
    return {
        "id": run_id,
        "name": "CI",
        "status": "completed",
        "conclusion": conclusion,
        "head_branch": branch,
        "run_attempt": attempt,
        "updated_at": (at or soon()).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "html_url": f"https://github.com/acme/shop/actions/runs/{run_id}",
        **more,
    }


def soon():
    return datetime.now(UTC) + timedelta(seconds=5)  # GitHub's times have no fraction of a second


def looked(session) -> int:
    n = merge_watch.check_ci(session)
    session.expire_all()
    return n


def listings(ci):
    return [r for r in ci["requests"] if r.url.path == "/repos/acme/shop/actions/runs"]


def test_github_is_not_asked_until_a_rule_checks_it(client, auth, ci, session):
    turn_on(client, auth)  # the CI rule that waits for a webhook
    ci["finished_runs"] = [failed()]
    assert looked(session) == 0 and listings(ci) == [] and session.query(AgentRun).count() == 0


def test_a_failed_run_is_investigated_with_no_webhook_and_nothing_is_posted(client, auth, ci, session):
    turn_on(client, auth, watch_ci=True)
    ci["finished_runs"] = [failed()]
    assert looked(session) == 1
    run = session.query(AgentRun).one()
    assert run.event == "ci_failure" and run.status == "started" and run.title == "CI failed on main"
    assert "asked GitHub and saw that workflow run 501 failed" in run.detail["trace"][0]["what"]
    assert session.query(Investigation).one().source == "ci_auto"
    assert all(r.method == "GET" for r in ci["requests"] if r.url.host == "api.github.com")
    (asked,) = listings(ci)
    assert asked.url.params["status"] == "completed"
    assert client.get("/api/automations", headers=auth).json()["ci_check"]["problems"] == []


def test_one_attempt_is_handled_once_however_it_is_heard_of_and_a_new_attempt_again(client, auth, ci, session):
    turn_on(client, auth, watch_ci=True, daily_limit=50)
    ci["finished_runs"] = [failed()]
    assert looked(session) == 1 and looked(session) == 0
    assert ci["send"]() == {"automation": []}  # the webhook for the same attempt, arriving late
    ci["finished_runs"] = [failed(attempt=2)]
    assert looked(session) == 1
    assert session.query(AgentRun).count() == 2


def test_what_did_not_fail_and_what_failed_before_the_switch_is_left_alone(client, auth, ci, session):
    turn_on(client, auth, watch_ci=True)
    ci["finished_runs"] = [
        failed(501, conclusion="success"),
        failed(502, conclusion="cancelled"),
        failed(503, at=datetime.now(UTC) - timedelta(hours=1)),
    ]
    assert looked(session) == 0 and session.query(AgentRun).count() == 0


def test_a_server_that_was_off_for_long_takes_up_only_the_last_week(client, auth, ci, session):
    turn_on(client, auth, watch_ci=True)
    rule = session.query(AgentRule).one()
    rule.watch_ci_since = datetime.now(UTC) - timedelta(days=60)
    session.commit()
    ci["finished_runs"] = [failed(at=datetime.now(UTC) - timedelta(days=8))]
    assert looked(session) == 0
    ci["finished_runs"] = [failed(at=datetime.now(UTC) - timedelta(days=6), conclusion="timed_out")]
    assert looked(session) == 1


def test_several_failures_are_taken_one_a_look_and_none_while_one_is_being_read(client, auth, ci, session):
    turn_on(client, auth, watch_ci=True, daily_limit=50)
    ci["run_ids"] = (501, 502)
    ci["finished_runs"] = [failed(502, at=soon() + timedelta(seconds=9)), failed(501)]
    assert looked(session) == 1  # the one that failed first
    first = session.query(AgentRun).one()
    assert first.event_key == "501-1"
    first.detail = {**first.detail, "working": True}  # its log is still being read
    session.commit()
    assert looked(session) == 0 and session.query(AgentRun).count() == 1  # the other is not recorded as skipped
    first.detail = {k: v for k, v in first.detail.items() if k != "working"}
    session.commit()
    assert looked(session) == 1
    assert {r.event_key for r in session.query(AgentRun)} == {"501-1", "502-1"}


def test_the_branch_rule_the_daily_limit_and_pause_apply(client, auth, ci, session):
    turn_on(client, auth, watch_ci=True, daily_limit=1)
    ci["finished_runs"] = [failed(501, branch="feature/x")]
    assert looked(session) == 0
    assert "Not the main branch" in session.query(AgentRun).one().reason
    ci["finished_runs"] = [failed(502)]
    ci["run_ids"] = (501, 502, 503, 504)
    assert looked(session) == 1
    ci["finished_runs"] = [failed(503)]
    assert looked(session) == 0
    assert "limit of 1 automatic investigations" in session.query(AgentRun).filter_by(event_key="503-1").one().reason
    client.put("/api/automations/controls", headers=auth, json={"paused": True, "token_budget": 0})
    ci["finished_runs"] = [failed(504)]
    assert looked(session) == 0
    assert "paused" in session.query(AgentRun).filter_by(event_key="504-1").one().reason


def test_a_failure_of_a_pull_request_leaves_a_draft_comment_to_approve(client, auth, ci, session):
    turn_on(client, auth, watch_ci=True)
    ci["finished_runs"] = [failed(pull_requests=[{"number": 7}], head_sha="abc123def4567890")]
    assert looked(session) == 1
    kinds = sorted(d.kind for d in session.query(AgentDraft))
    assert kinds == ["investigation", "pr_comment"]
    assert not ci.get("posted")


def test_a_refusal_from_github_is_shown_on_the_ci_card_only(client, auth, ci, session):
    turn_on(client, auth, watch_ci=True)
    ci["runs_status"] = 403
    assert looked(session) == 0
    page = client.get("/api/automations", headers=auth).json()
    assert page["ci_check"]["problems"][0].startswith("shop: ") and page["merge_check"]["problems"] == []


def test_saving_again_keeps_the_start_time_and_the_switch_is_for_ci_rules_only(client, auth, ci, session):
    turn_on(client, auth, watch_ci=True)
    rule = session.query(AgentRule).one()
    old = datetime.now(UTC) - timedelta(days=3)
    rule.watch_ci_since = old
    session.commit()
    turn_on(client, auth, watch_ci=True, daily_limit=9)
    session.expire_all()
    assert session.query(AgentRule).one().watch_ci_since.replace(tzinfo=None) == old.replace(tzinfo=None)
    turn_on(client, auth, event="pr_review", watch_ci=True)
    events = client.get("/api/automations", headers=auth).json()["events"]
    assert events["ci_failure"]["all"]["watch_ci"] is True and events["pr_review"]["all"]["watch_ci"] is False
