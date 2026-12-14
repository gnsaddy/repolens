"""Merged pull requests are found by asking GitHub, with no webhook, and reviewed once."""

from datetime import UTC, datetime, timedelta

from repolens.models import AgentDraft, AgentRule, AgentRun, PersonaRun
from repolens.services import automations as svc
from repolens.services import merge_watch
from tests.test_automations import ci, index_it, turn_on_pr  # noqa: F401  (fixture: a mock GitHub)
from tests.test_personas import model  # noqa: F401  (fixture: a fake model)


def pull(number=7, merged: datetime | None = None, base="main", **more):
    return {
        "number": number,
        "title": "Fix the user lookup",
        "state": "closed",
        "merged_at": merged.strftime("%Y-%m-%dT%H:%M:%SZ") if merged else None,
        "head": {"sha": "abc123def4567890"},
        "base": {"ref": base},
        "html_url": f"https://github.com/acme/shop/pull/{number}",
        **more,
    }


def soon():
    return datetime.now(UTC) + timedelta(seconds=5)  # GitHub's times have no fraction of a second


def watch(client, auth, ci, session, **rule):
    index_it(session, ci["repo"]["id"])
    turn_on_pr(client, auth, on_merge=True, **rule)


def looked(session) -> int:
    n = merge_watch.check(session)
    session.expire_all()
    return n


def listings(ci):
    return [r for r in ci["requests"] if r.url.path == "/repos/acme/shop/pulls"]


def test_nothing_is_asked_of_github_until_a_rule_reviews_merges(client, auth, ci, session):
    turn_on_pr(client, auth)  # reviews opened pull requests, not merged ones
    ci["closed_pulls"] = [pull(merged=soon())]
    assert looked(session) == 0 and listings(ci) == [] and session.query(AgentRun).count() == 0


def test_a_merged_pull_request_is_reviewed_with_no_webhook_and_only_drafted(client, auth, ci, session, model):
    watch(client, auth, ci, session)
    ci["closed_pulls"] = [pull(merged=soon())]
    assert looked(session) == 1
    run = session.query(AgentRun).one()
    assert run.event == "pr_review" and run.status == "started" and run.title == "PR #7: Fix the user lookup"
    assert "was merged" in run.detail["trace"][0]["what"]
    assert session.query(PersonaRun).count() == 2
    assert session.query(AgentDraft).one().status == "new"
    assert all(r.method == "GET" for r in ci["requests"] if r.url.host == "api.github.com")  # nothing is posted
    (asked,) = listings(ci)
    assert asked.url.params["state"] == "closed" and asked.url.params["sort"] == "updated"


def test_the_same_merge_is_reviewed_once(client, auth, ci, session, model):
    watch(client, auth, ci, session)
    ci["closed_pulls"] = [pull(merged=soon())]
    assert looked(session) == 1 and looked(session) == 0
    assert session.query(AgentRun).count() == 1


def test_a_merge_is_reviewed_even_if_the_pull_request_was_reviewed_when_it_was_opened(client, auth, ci, session, model):
    watch(client, auth, ci, session)
    ci["send_pr"]()
    ci["closed_pulls"] = [pull(merged=soon())]
    assert looked(session) == 1
    assert session.query(AgentRun).count() == 2


def test_closed_without_merging_and_merged_before_the_switch_are_left_alone(client, auth, ci, session, model):
    watch(client, auth, ci, session)
    ci["closed_pulls"] = [pull(7, merged=None), pull(8, merged=datetime.now(UTC) - timedelta(hours=1))]
    assert looked(session) == 0 and session.query(AgentRun).count() == 0


def test_a_server_that_was_off_for_long_reviews_only_the_last_week(client, auth, ci, session, model):
    watch(client, auth, ci, session)
    rule = session.query(AgentRule).one()
    rule.on_merge_since = datetime.now(UTC) - timedelta(days=60)
    session.commit()
    ci["closed_pulls"] = [pull(7, merged=datetime.now(UTC) - timedelta(days=8))]
    assert looked(session) == 0
    ci["closed_pulls"] = [pull(7, merged=datetime.now(UTC) - timedelta(days=6))]
    assert looked(session) == 1


def test_saving_the_rule_again_keeps_the_start_time_and_turning_it_on_again_moves_it(client, auth, ci, session):
    turn_on_pr(client, auth, on_merge=True)
    rule = session.query(AgentRule).one()
    old = datetime.now(UTC) - timedelta(days=3)
    rule.on_merge_since = old
    session.commit()

    def since():
        session.expire_all()
        return session.query(AgentRule).one().on_merge_since.replace(tzinfo=None)

    turn_on_pr(client, auth, on_merge=True, daily_limit=9)
    assert since() == old.replace(tzinfo=None)
    turn_on_pr(client, auth, on_merge=False)
    turn_on_pr(client, auth, on_merge=True)
    assert since() > (datetime.now(UTC) - timedelta(minutes=1)).replace(tzinfo=None)


def test_the_branch_rule_the_daily_limit_and_pause_apply_to_merges(client, auth, ci, session, model):
    watch(client, auth, ci, session, daily_limit=1)
    ci["closed_pulls"] = [pull(7, merged=soon(), base="release")]
    assert looked(session) == 0
    assert "Not a pull request into main" in session.query(AgentRun).one().reason
    ci["closed_pulls"] = [pull(8, merged=soon()), pull(9, merged=soon() + timedelta(seconds=5))]
    ci["pr_numbers"] = (7, 8, 9)
    looked(session)
    reasons = [r.reason for r in session.query(AgentRun).filter(AgentRun.title.like("PR #9%"))]
    assert reasons and "limit of 1 reviewed pull requests" in reasons[0]
    client.put("/api/automations/controls", headers=auth, json={"paused": True, "token_budget": 0})
    ci["closed_pulls"] = [pull(10, merged=soon())]
    assert looked(session) == 0
    assert "paused" in session.query(AgentRun).filter(AgentRun.title.like("PR #10%")).one().reason


def test_a_repositorys_own_rule_wins_over_the_rule_for_all(client, auth, ci, session, model):
    watch(client, auth, ci, session)
    turn_on_pr(client, auth, ci["repo"]["id"], on_merge=False)
    ci["closed_pulls"] = [pull(merged=soon())]
    assert looked(session) == 0 and listings(ci) == []


def test_a_refusal_from_github_is_shown_on_the_agent_page(client, auth, ci, session):
    watch(client, auth, ci, session)
    ci["list_status"] = 403
    assert looked(session) == 0
    shown = client.get("/api/automations", headers=auth).json()["merge_check"]
    assert shown["at"] and len(shown["problems"]) == 1 and shown["problems"][0].startswith("shop: ")
    ci["list_status"] = None
    looked(session)
    assert client.get("/api/automations", headers=auth).json()["merge_check"]["problems"] == []


def test_without_a_github_connection_the_page_says_so(client, auth, ci, session):
    watch(client, auth, ci, session)
    assert client.delete("/api/github/connection", headers=auth).status_code in (200, 204)
    assert looked(session) == 0
    assert "not connected" in merge_watch.last_check(session.query(AgentRule).one().org_id)["problems"][0]


def test_the_merge_switch_belongs_to_pull_request_rules_only(client, auth, ci):
    client.put("/api/automations/rules/all", headers=auth, json={"enabled": True, "on_merge": True})
    events = client.get("/api/automations", headers=auth).json()["events"]
    assert events["ci_failure"]["all"]["on_merge"] is False
    turn_on_pr(client, auth, on_merge=True)
    assert client.get("/api/automations", headers=auth).json()["events"]["pr_review"]["all"]["on_merge"] is True


def test_the_review_cap_is_counted_for_each_repository(client, auth, ci, session, model):
    watch(client, auth, ci, session, daily_limit=50)
    org = session.query(AgentRule).one().org_id
    for n in range(svc.MAX_REVIEWS_PER_PR):  # another repository has used up the cap for its own pull request 7
        session.add(AgentRun(org_id=org, repo_id="other", event="pr_review", event_key=f"7-{n}", status="started"))
    session.commit()
    ci["closed_pulls"] = [pull(merged=soon())]
    assert looked(session) == 1
