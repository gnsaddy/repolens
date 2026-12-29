"""Keeping indexes fresh without anyone clicking: try a failed index again, and index what changed once a day."""

import logging
import re
import threading
from collections.abc import Callable
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

from sqlalchemy import select, update
from sqlalchemy.orm import Session

from ..config import get_settings
from ..db import session_factory
from ..models import Repository
from ..telemetry import INDEX_RETRIES
from . import check_errors, gitops
from .indexer import branch_ref, clone_auth_for

log = logging.getLogger("repolens.indexer")

# Errors another try cannot fix: the path, the address, the branch or the credentials are wrong.
PERMANENT = re.compile(
    r"not a git repository|does not appear to be a git|repository\b[^\n]{0,200}not found|authentication failed|"
    r"could not read username|"
    r"permission denied|access denied|no such file|not found in the repository|only https|invalid ",
    re.I,
)
STUCK_AFTER = timedelta(hours=3)  # an index that has said "indexing" this long was cut short
_lock = threading.Lock()
_tries: dict[str, int] = {}  # repository id -> retries made since its last success
_waiting: set[str] = set()  # repository ids with a retry already on its way


def retryable(error: str | None) -> bool:
    """A timeout or a dropped connection can pass by itself; a wrong path or password cannot."""
    return not (error and PERMANENT.search(error))


def after_run(
    repo_id: str,
    status: str,
    error: str | None,
    schedule: Callable[[str], None],
    delays: list[float],
    timer: Callable[..., Any] = threading.Timer,  # the API passes one that queues a durable job
) -> float | None:
    """Called when an index finishes. On a failure that can pass, schedules another try; returns the wait in seconds."""
    with _lock:
        if status == "completed":
            _tries.pop(repo_id, None)
            return None
        made = _tries.get(repo_id, 0)
        if status != "failed" or not retryable(error) or made >= len(delays) or repo_id in _waiting:
            if status == "failed" and not retryable(error):
                _tries.pop(repo_id, None)
            return None
        _tries[repo_id] = made + 1
        _waiting.add(repo_id)
    wait = delays[made]
    log.info(
        "indexing %s failed (%s); trying again in %.0fs (try %d of %d)", repo_id, error, wait, made + 1, len(delays)
    )
    INDEX_RETRIES.inc()
    t = timer(wait, _again, args=(repo_id, schedule))
    t.daemon = True
    t.start()
    return wait


def _again(repo_id: str, schedule: Callable[[str], None]) -> None:
    with _lock:
        _waiting.discard(repo_id)
    with session_factory()() as db:
        repo = db.get(Repository, repo_id)
        if repo is None or repo.status != "error":  # deleted, or someone already fixed it
            return
    schedule(repo_id)


def changed(db: Session, repo: Repository) -> bool:
    """Whether the repository needs indexing again: it never finished, its last index failed, or its code moved on.
    A repository that cannot be reached right now is left for the next pass, with the reason saved on it."""
    if repo.source == "docs":
        return False
    if repo.status in ("indexing", "pending"):  # running now, unless the server stopped in the middle long ago
        stamp = repo.updated_at if repo.updated_at.tzinfo else repo.updated_at.replace(tzinfo=UTC)
        return datetime.now(UTC) - stamp > STUCK_AFTER
    if repo.status == "error" or not repo.indexed_sha:
        return True
    auth = None
    try:
        if repo.source == "local":
            head = gitops.head_sha(str(Path(repo.url).expanduser().resolve()), branch_ref(repo))
        else:
            auth = clone_auth_for(db, repo.org_id, repo.url)
            head = gitops.remote_head(repo.url, repo.branch, auth)
    except gitops.GitError as e:
        log.info("could not check %s for changes: %s", repo.name, check_errors.safe_detail(str(e)))
        _record_check(db, repo, check_errors.explain(str(e), repo.source, repo.url, repo.branch, auth is not None))
        return False
    if not head:  # the remote answered, but without the branch: the index would go stale without a word
        what = f"branch {repo.branch}" if repo.branch else "default branch"
        _record_check(db, repo, f"The repository did not report a commit for its {what}. It may be renamed or deleted.")
        return False
    _record_check(db, repo, None)
    return head != repo.indexed_sha


def _record_check(db: Session, repo: Repository, error: str | None) -> None:
    """Save when the repository was checked and why it failed. `updated_at` is left alone: nothing was indexed."""
    db.execute(
        update(Repository)
        .where(Repository.id == repo.id)
        .values(last_checked_at=datetime.now(UTC), check_error=error, updated_at=Repository.updated_at)
    )
    db.commit()


def daily_pass(db: Session, schedule: Callable[[str], None]) -> list[str]:
    """Queue an index for every repository that changed. Returns their names."""
    queued = []
    for repo_id in list(db.scalars(select(Repository.id))):  # each check commits, so no cursor is held open
        repo = db.get(Repository, repo_id)
        if repo is not None and changed(db, repo):
            schedule(repo.id)
            queued.append(repo.name)
    if queued:
        log.info("daily re-index queued for %s", ", ".join(queued))
    return queued


def hours() -> float:
    return get_settings().auto_reindex_hours
