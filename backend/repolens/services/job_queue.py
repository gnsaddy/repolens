"""Background work kept in the database instead of in a thread pool's memory.

`submit(fn, *args)` writes a row to the `jobs` table; workers started by the API (`Workers`) take rows one at a time
and run them. Because the work lives in the database:

- a restart or a crash loses nothing: queued work runs once the API is back, and work a dead worker was holding is
  taken again once its lease runs out (only for tasks that are safe to run twice, see `task(recover=...)`);
- several API pods can share the work: on PostgreSQL a worker takes a row with `FOR UPDATE SKIP LOCKED`, and on every
  database the take is a compare-and-set update, so two workers never run the same job;
- a retry after a wait is a job with a later `run_after`, not a timer in memory.

SQLite keeps working for development (one process, the compare-and-set update keeps it safe). Tests set
`REPOLENS_RUN_JOBS_INLINE=true`, which runs the work straight away in the caller, as before.
"""

from __future__ import annotations

import json
import logging
import os
import socket
import threading
import traceback
import uuid
from collections.abc import Callable
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from typing import Any

from sqlalchemy import and_, delete, or_, select, update
from sqlalchemy.orm import Session

from ..config import get_settings
from ..db import session_factory
from ..models import Job
from ..security import redact_secrets

log = logging.getLogger("repolens.jobs")

# How many jobs of each kind one API process runs at once: the sizes of the thread pools this replaces.
QUEUES: dict[str, int] = {"rca": 4, "index": 2, "automation": 2}
MAX_ATTEMPTS = 3  # a job whose worker died this many times is given up, so a job that kills its worker cannot loop
KEEP_FAILED = timedelta(days=7)
# Modules that define tasks. A worker imports them before it starts, so a row never names an unknown task.
TASK_MODULES = (
    "repolens.api.repos",
    "repolens.api.github",
    "repolens.services.investigations",
    "repolens.services.automations",
    "repolens.services.agent_commands",
    "repolens.services.agent_triggers",
    "repolens.services.wiki_import",
)


@dataclass(frozen=True)
class Task:
    name: str
    fn: Callable[..., Any]
    queue: str
    recover: bool  # safe to run again from the start if its worker died part way through


_tasks: dict[str, Task] = {}
_wake = threading.Event()


def _name(fn: Callable[..., Any]) -> str:
    return f"{fn.__module__}.{fn.__qualname__}"


def task(queue: str, recover: bool = True) -> Callable[[Callable[..., Any]], Callable[..., Any]]:
    """Mark a function as background work. Only marked functions can be queued, so a row in the table can never
    make a worker call anything else."""
    if queue not in QUEUES:
        raise ValueError(f"unknown queue {queue!r}")

    def mark(fn: Callable[..., Any]) -> Callable[..., Any]:
        _tasks[_name(fn)] = Task(_name(fn), fn, queue, recover)
        return fn

    return mark


def submit(fn: Callable[..., Any], *args: Any, delay: float = 0.0, key: str | None = None) -> str | None:
    """Queue `fn(*args)` to run in the background after `delay` seconds; returns the job id. The arguments must be
    plain JSON values (ids, names, numbers). With REPOLENS_RUN_JOBS_INLINE it runs now, in the caller."""
    if get_settings().run_jobs_inline:
        fn(*args)
        return None
    t = _tasks.get(_name(fn))
    if t is None:
        raise ValueError(f"{_name(fn)} is not marked as a background task")
    stored = json.loads(json.dumps(list(args)))  # fails here, in the caller, on anything that is not plain data
    job = Job(
        task=t.name,
        queue=t.queue,
        args=stored,
        key=key,
        status="queued",
        attempts=0,
        run_after=datetime.now(UTC) + timedelta(seconds=max(delay, 0.0)),
    )
    with session_factory()() as db:
        db.add(job)
        db.commit()
        job_id = job.id
    _wake.set()
    return job_id


def live_keys(db: Session, prefix: str) -> set[str]:
    """Keys of jobs still waiting or running whose key starts with `prefix` (e.g. "investigation:")."""
    rows = db.scalars(select(Job.key).where(Job.key.startswith(prefix), Job.status.in_(("queued", "running"))))
    return {k for k in rows if k}


def _takeable(queue: str, now: datetime):  # type: ignore[no-untyped-def]
    return and_(
        Job.queue == queue,
        or_(
            and_(Job.status == "queued", Job.run_after <= now),
            and_(Job.status == "running", Job.locked_until < now),  # its worker died: take it again
        ),
    )


def claim(db: Session, queue: str, worker: str, lease_s: float) -> Job | None:
    """Take the next job of `queue` that is due, or None. Safe with any number of workers and processes."""
    now = datetime.now(UTC)
    q = select(Job.id).where(_takeable(queue, now)).order_by(Job.run_after).limit(1)
    if db.get_bind().dialect.name == "postgresql":
        q = q.with_for_update(skip_locked=True)
    job_id = db.scalar(q)
    if job_id is None:
        db.rollback()
        return None
    took = db.execute(
        update(Job)
        .where(Job.id == job_id, _takeable(queue, now))  # still free: another worker may have taken it meanwhile
        .values(
            status="running",
            locked_by=worker,
            locked_until=now + timedelta(seconds=lease_s),
            attempts=Job.attempts + 1,
        )
        .execution_options(synchronize_session=False)
    )
    db.commit()
    if took.rowcount != 1:  # type: ignore[attr-defined]
        return None
    return db.get(Job, job_id, populate_existing=True)  # the update above bypassed the session's copy


def run(db: Session, job: Job, worker: str) -> str:
    """Run a job that `claim` handed to `worker`; returns "done", "failed" or "given up"."""
    t = _tasks.get(job.task)
    again = job.attempts > 1  # the worker that held it before stopped part way through
    if t is None or (again and (not t.recover or job.attempts > MAX_ATTEMPTS)):
        why = (
            f"unknown task {job.task}"
            if t is None
            else "the worker running it stopped before it finished, and running it again is not safe"
            if not t.recover
            else f"the worker running it stopped {job.attempts - 1} times"
        )
        log.warning("giving up job %s (%s): %s", job.id, job.task, why)
        _finish(db, job.id, worker, "failed", why)
        return "given up"
    if again:
        log.warning("running job %s (%s) again: its worker stopped before it finished", job.id, job.task)
    args = list(job.args)
    db.commit()  # give the connection back: a job can run for minutes and opens a session of its own
    try:
        t.fn(*args)
    except Exception as e:  # the task's own error handling missed it: keep it visible on the row
        log.error("background job %s (%s) failed:\n%s", job.id, job.task, redact_secrets(traceback.format_exc()))
        _finish(db, job.id, worker, "failed", redact_secrets(f"{type(e).__name__}: {e}")[:500])
        return "failed"
    _finish(db, job.id, worker, "done", None)
    return "done"


def _finish(db: Session, job_id: str, worker: str, status: str, error: str | None) -> None:
    mine = and_(Job.id == job_id, Job.locked_by == worker)
    if status == "done":
        db.execute(delete(Job).where(mine).execution_options(synchronize_session=False))
    else:
        db.execute(
            update(Job)
            .where(mine)
            .values(status="failed", error=error, finished_at=datetime.now(UTC), locked_until=None)
            .execution_options(synchronize_session=False)
        )
    db.commit()


def heartbeat(db: Session, worker: str, lease_s: float) -> None:
    """Keep the leases of this worker's running jobs alive, and drop failed jobs older than a week."""
    now = datetime.now(UTC)
    db.execute(
        update(Job)
        .where(Job.locked_by == worker, Job.status == "running")
        .values(locked_until=now + timedelta(seconds=lease_s))
        .execution_options(synchronize_session=False)
    )
    db.execute(
        delete(Job)
        .where(Job.status == "failed", Job.finished_at < now - KEEP_FAILED)
        .execution_options(synchronize_session=False)
    )
    db.commit()


def load_tasks() -> None:
    import importlib

    for m in TASK_MODULES:
        importlib.import_module(m)


class Workers:
    """The threads of one API process that take and run jobs."""

    def __init__(
        self, queues: dict[str, int] | None = None, poll_s: float | None = None, lease_s: float | None = None
    ) -> None:
        s = get_settings()
        self.queues = dict(QUEUES if queues is None else queues)
        self.poll_s = s.job_poll_seconds if poll_s is None else poll_s
        self.lease_s = s.job_lease_seconds if lease_s is None else lease_s
        self.id = f"{socket.gethostname()}:{os.getpid()}:{uuid.uuid4().hex[:8]}"[:100]
        self._stop = threading.Event()
        self._threads: list[threading.Thread] = []

    def start(self) -> None:
        load_tasks()
        for queue, n in self.queues.items():
            for i in range(n):
                th = threading.Thread(target=self._loop, args=(queue,), name=f"job-{queue}-{i}", daemon=True)
                th.start()
                self._threads.append(th)
        hb = threading.Thread(target=self._beat, name="job-heartbeat", daemon=True)
        hb.start()
        self._threads.append(hb)
        log.info("started background workers %s as %s", self.queues, self.id)

    def stop(self, wait_s: float = 5.0) -> None:
        self._stop.set()
        _wake.set()
        for th in self._threads:
            th.join(wait_s / max(len(self._threads), 1))

    def _loop(self, queue: str) -> None:
        while not self._stop.is_set():
            try:
                with session_factory()() as db:
                    job = claim(db, queue, self.id, self.lease_s)
                    if job is not None:
                        run(db, job, self.id)
                        continue
            except Exception:  # a database hiccup must not end the thread
                log.exception("background worker for %s could not take a job", queue)
            if _wake.wait(self.poll_s):
                _wake.clear()

    def _beat(self) -> None:
        every = max(self.lease_s / 3, 1.0)
        while not self._stop.wait(every):
            try:
                with session_factory()() as db:
                    heartbeat(db, self.id, self.lease_s)
            except Exception:
                log.exception("could not renew the leases of running background jobs")
