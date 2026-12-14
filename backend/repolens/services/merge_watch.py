"""Hear of merged pull requests and failed CI runs by asking GitHub, so no webhook or public address is needed.

For every repository whose rule has the switch on, RepoLens asks GitHub each `REPOLENS_MERGE_CHECK_SECONDS`:

* pull request rules with "review merged pull requests": the recently updated closed pull requests, to start the usual
  review for one merged since the switch was turned on;
* CI failure rules with "check GitHub for failures": the recently made finished workflow runs, to start the usual
  investigation for one that failed since then. One at a time in a workspace, so that the daily limit, which counts
  investigations once they exist, cannot be passed by several failures found together. The rest wait for a later look.

Nothing older than `LOOKBACK` is taken up, so a server that was off for long does not work through a backlog. It only
reads from GitHub. What starts has the same branch rule, daily limit, pause and token budget as from a webhook."""

import logging
from collections.abc import Callable
from datetime import UTC, datetime, timedelta

from fastapi import HTTPException
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from ..models import AgentRule, AgentRun, Repository
from . import agent_controls, automations
from .github import GitHubClient, GitHubError, parse_github_repo

log = logging.getLogger("repolens.automations")
LOOKBACK = timedelta(days=7)
LISTED = 30  # the most recently updated closed pull requests asked for, for each repository
RUNS_LISTED = 50  # the most recently made finished workflow runs asked for, for each repository
FAILED = ("failure", "timed_out")

# What the last look of each workspace found, for the Agent page. Kept in memory: a restart looks again at once.
_state: dict[tuple[str, str], dict] = {}


def last_check(org_id: str, event: str = automations.PR) -> dict:
    return _state.get((org_id, event)) or {"at": None, "problems": []}


def _utc(value: datetime) -> datetime:
    return value if value.tzinfo else value.replace(tzinfo=UTC)  # SQLite gives times back without a zone


def _when(text: str | None) -> datetime | None:
    try:
        return _utc(datetime.fromisoformat(str(text).replace("Z", "+00:00"))) if text else None
    except ValueError:
        return None


def _watched(
    db: Session,
    event: str,
    switch,  # type: ignore[no-untyped-def]
    now: datetime,
    unconnected: str,
    look: Callable[[str, str, str, AgentRule, GitHubClient], int],
) -> int:
    """Run `look` for every repository whose rule for `event` has `switch` on. One repository that cannot be read does
    not stop the others; why is kept for the Agent page."""
    from ..api.github import make_client  # imported here: the api package imports this one

    watching = (AgentRule.event == event, AgentRule.enabled.is_(True), switch.is_(True))
    orgs = db.scalars(select(AgentRule.org_id).where(*watching).distinct()).all()
    started = 0
    for org_id in orgs:
        problems: list[str] = []
        client = None
        repos = db.scalars(
            select(Repository).where(Repository.org_id == org_id, Repository.source == "git").order_by(Repository.name)
        ).all()
        for repo_id, name, url in [(r.id, r.name, r.url) for r in repos]:
            rule = automations.rule_for(db, org_id, repo_id, event)
            full = parse_github_repo(url)
            if rule is None or not getattr(rule, switch.key) or not full:
                continue
            if client is None:
                try:
                    client = make_client(db, org_id)
                except HTTPException:
                    problems.append(unconnected)
                    break
            try:
                started += look(org_id, repo_id, full, rule, client)
            except GitHubError as e:
                problems.append(f"{name}: {e}"[:300])
        if problems:
            log.warning("github check (%s): %s", event, "; ".join(problems))
        _state[(org_id, event)] = {"at": now, "problems": problems[:5]}
    return started


def _since(turned_on: datetime | None, now: datetime) -> datetime:
    return max(_utc(turned_on or now), now - LOOKBACK)


def check_merges(db: Session, now: datetime | None = None) -> int:
    """Look for newly merged pull requests and start their reviews. Returns how many started."""
    now = now or datetime.now(UTC)

    def look(org_id: str, repo_id: str, full: str, rule: AgentRule, client: GitHubClient) -> int:
        since = _since(rule.on_merge_since, now)
        merged = sorted(
            (
                p
                for p in client.list_pulls_state(full, "closed", LISTED)
                if (at := _when(p.get("merged_at"))) and at >= since
            ),
            key=lambda p: str(p.get("merged_at")),
        )
        n = 0
        for pull in merged:
            try:
                n += bool(automations.start_merged_review(db, org_id, repo_id, pull, full))
            except IntegrityError:  # another process recorded the same merge first
                db.rollback()
        return n

    return _watched(
        db,
        automations.PR,
        AgentRule.on_merge,
        now,
        "GitHub is not connected, so merged pull requests cannot be seen",
        look,
    )


def _reading_ci(db: Session, org_id: str) -> bool:
    going = (AgentRun.org_id == org_id, AgentRun.event == automations.CI, AgentRun.status == "started")
    runs = db.scalars(select(AgentRun).where(*going))
    return any(agent_controls.working(r) for r in runs)


def check_ci(db: Session, now: datetime | None = None) -> int:
    """Look for newly failed workflow runs and start investigating them, one at a time. Returns how many started."""
    now = now or datetime.now(UTC)

    def look(org_id: str, repo_id: str, full: str, rule: AgentRule, client: GitHubClient) -> int:
        since = _since(rule.watch_ci_since, now)
        failed = sorted(
            (
                r
                for r in client.list_finished_runs(full, RUNS_LISTED)
                # `updated_at` of a finished run is when it finished (or was last re-run)
                if r.get("conclusion") in FAILED and (at := _when(r.get("updated_at"))) and at >= since
            ),
            key=lambda r: str(r.get("updated_at")),
        )
        n = 0
        for run in failed:
            if _reading_ci(db, org_id):
                break  # the rest are not recorded yet, so a later look takes them up
            try:
                n += bool(automations.start_found_failure(db, org_id, repo_id, run, full))
            except IntegrityError:  # a webhook or another process recorded it first
                db.rollback()
            if n:
                break
        return n

    return _watched(
        db, automations.CI, AgentRule.watch_ci, now, "GitHub is not connected, so failed CI runs cannot be seen", look
    )


def check(db: Session, now: datetime | None = None) -> int:
    """One look at GitHub for everything that is watched without a webhook."""
    return check_merges(db, now) + check_ci(db, now)
