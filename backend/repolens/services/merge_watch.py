"""Review a pull request when it is merged, by asking GitHub, so no webhook or public address is needed.

For every repository whose pull request rule has "review merged pull requests" on, RepoLens lists the closed pull
requests each `REPOLENS_MERGE_CHECK_SECONDS` and starts the usual review for one merged since the switch was turned on
(and at most `LOOKBACK` ago, so a server that was off for long does not review a backlog). It only reads from GitHub.
The review itself is the one every pull request gets, with the same branch rule, daily limit, pause and token budget,
and it ends as a draft in the Inbox that an admin posts or not."""

import logging
from datetime import UTC, datetime, timedelta

from fastapi import HTTPException
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from ..models import AgentRule, Repository
from . import automations
from .github import GitHubError, parse_github_repo

log = logging.getLogger("repolens.automations")
LOOKBACK = timedelta(days=7)
LISTED = 30  # the most recently updated closed pull requests asked for, for each repository

# What the last check of each workspace found, for the Agent page. Kept in memory: a restart checks again at once.
_state: dict[str, dict] = {}


def last_check(org_id: str) -> dict:
    return _state.get(org_id) or {"at": None, "problems": []}


def _utc(value: datetime) -> datetime:
    return value if value.tzinfo else value.replace(tzinfo=UTC)  # SQLite gives times back without a zone


def _when(text: str | None) -> datetime | None:
    try:
        return _utc(datetime.fromisoformat(str(text).replace("Z", "+00:00"))) if text else None
    except ValueError:
        return None


def check(db: Session, now: datetime | None = None) -> int:
    """Look for newly merged pull requests in every watched repository and start their reviews. Returns how many
    started. One repository that cannot be read does not stop the others; why is kept for the Agent page."""
    from ..api.github import make_client  # imported here: the api package imports this one

    now = now or datetime.now(UTC)
    orgs = db.scalars(
        select(AgentRule.org_id)
        .where(AgentRule.event == automations.PR, AgentRule.enabled.is_(True), AgentRule.on_merge.is_(True))
        .distinct()
    ).all()
    started = 0
    for org_id in orgs:
        problems: list[str] = []
        client = None
        repos = db.scalars(
            select(Repository).where(Repository.org_id == org_id, Repository.source == "git").order_by(Repository.name)
        ).all()
        for repo_id, name, url in [(r.id, r.name, r.url) for r in repos]:
            rule = automations.rule_for(db, org_id, repo_id, automations.PR)
            full = parse_github_repo(url)
            if rule is None or not rule.on_merge or not full:
                continue
            if client is None:
                try:
                    client = make_client(db, org_id)
                except HTTPException:
                    problems.append("GitHub is not connected, so merged pull requests cannot be seen")
                    break
            since = max(_utc(rule.on_merge_since or now), now - LOOKBACK)
            try:
                pulls = client.list_pulls_state(full, "closed", LISTED)
            except GitHubError as e:
                problems.append(f"{name}: {e}"[:300])
                continue
            merged = sorted(
                (p for p in pulls if (at := _when(p.get("merged_at"))) and at >= since),
                key=lambda p: str(p.get("merged_at")),
            )
            for pull in merged:
                try:
                    started += bool(automations.start_merged_review(db, org_id, repo_id, pull, full))
                except IntegrityError:  # another process recorded the same merge first
                    db.rollback()
        if problems:
            log.warning("merge check: %s", "; ".join(problems))
        _state[org_id] = {"at": now, "problems": problems[:5]}
    return started
