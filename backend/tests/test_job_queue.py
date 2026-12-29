"""Background work kept in the jobs table: it survives a restart, is never run twice at once, and a job whose worker
died is taken again only when that is safe. Runs on SQLite by default and on PostgreSQL with
REPOLENS_TEST_DATABASE_URL, like the rest of the suite."""

import os
import threading
import time
from datetime import UTC, datetime, timedelta

import pytest

from repolens import config, db
from repolens.models import Investigation, Job, Organization, User
from repolens.services import investigations, job_queue

ran: list[tuple] = []


@job_queue.task("index")
def remember(*args):  # type: ignore[no-untyped-def]
    ran.append(args)


@job_queue.task("automation", recover=False)
def post_once(*args):  # type: ignore[no-untyped-def]
    ran.append(("posted", *args))


@job_queue.task("index")
def explode():  # type: ignore[no-untyped-def]
    raise RuntimeError("boom token=ghp_abcdefghijklmnopqrstuvwxyz0123456789")


def not_a_task():  # type: ignore[no-untyped-def]
    pass


@pytest.fixture
def queue(monkeypatch, tmp_path):
    """A real database file (threads need their own connections), with background work queued, not run inline."""
    url = os.environ.get("REPOLENS_TEST_DATABASE_URL") or f"sqlite:///{tmp_path / 'jobs.db'}"
    monkeypatch.setenv("REPOLENS_DATABASE_URL", url)
    monkeypatch.setenv("REPOLENS_RUN_JOBS_INLINE", "false")
    config.get_settings.cache_clear()
    db.init_engine(url)
    db.create_all()
    if url.startswith("postgresql"):
        names = ", ".join(t.name for t in db.Base.metadata.sorted_tables)
        with db.get_engine().begin() as conn:
            conn.exec_driver_sql(f"TRUNCATE {names} RESTART IDENTITY CASCADE")
    ran.clear()
    yield db.session_factory()
    db.get_engine().dispose()


def _rows(factory):  # type: ignore[no-untyped-def]
    with factory() as s:
        return list(s.query(Job).order_by(Job.created_at))


def test_queued_work_waits_in_the_database_and_runs_once_taken(queue):
    job_id = job_queue.submit(remember, "repo-1", 3)
    assert ran == []  # nothing ran in the caller
    [row] = _rows(queue)
    assert (row.id, row.task, row.queue, row.args, row.status) == (
        job_id,
        f"{__name__}.remember",
        "index",
        ["repo-1", 3],
        "queued",
    )
    with queue() as s:
        job = job_queue.claim(s, "index", "w1", 60)
        assert job is not None and job.status == "running" and job.attempts == 1
        assert job_queue.run(s, job, "w1") == "done"
    assert ran == [("repo-1", 3)]
    assert _rows(queue) == []  # finished work leaves nothing behind


def test_work_queued_before_a_restart_runs_after_it(queue):
    job_queue.submit(remember, "before-restart")
    db.get_engine().dispose()  # the process that queued it is gone; a new one starts with fresh connections
    w = job_queue.Workers(queues={"index": 1}, poll_s=0.05, lease_s=30)
    w.start()
    try:
        for _ in range(100):
            if ran:
                break
            time.sleep(0.05)
    finally:
        w.stop()
    assert ran == [("before-restart",)]
    assert _rows(queue) == []


def test_a_worker_started_by_the_api_picks_up_new_work_at_once(queue):
    w = job_queue.Workers(queues={"index": 1}, poll_s=30, lease_s=30)  # a long poll: only the wake-up can be quick
    w.start()
    try:
        time.sleep(0.2)
        job_queue.submit(remember, "now")
        for _ in range(60):
            if ran:
                break
            time.sleep(0.05)
    finally:
        w.stop()
    assert ran == [("now",)]


def test_a_job_is_never_handed_to_two_workers(queue):
    for i in range(20):
        job_queue.submit(remember, i)
    taken: list[str] = []
    lock = threading.Lock()

    def take(name: str) -> None:
        while True:
            with queue() as s:
                job = job_queue.claim(s, "index", name, 60)
                if job is None:
                    if not any(r.status == "queued" for r in _rows(queue)):
                        return
                    continue
                with lock:
                    taken.append(job.id)

    threads = [threading.Thread(target=take, args=(f"w{i}",)) for i in range(4)]
    for t in threads:
        t.start()
    for t in threads:
        t.join(30)
    assert len(taken) == 20 and len(set(taken)) == 20


def test_a_running_job_does_not_hold_a_database_connection_of_its_own(queue, monkeypatch):
    job_queue.submit(remember, "repo-1")
    held = []
    monkeypatch.setitem(
        job_queue._tasks,
        f"{__name__}.remember",
        job_queue.Task(f"{__name__}.remember", lambda *a: held.append(s.in_transaction()), "index", True),
    )
    with queue() as s:
        job = job_queue.claim(s, "index", "w1", 60)
        assert job is not None and job_queue.run(s, job, "w1") == "done"
    assert held == [False]


def test_waiting_work_is_not_taken_before_its_time(queue):
    job_queue.submit(remember, "later", delay=3600)
    with queue() as s:
        assert job_queue.claim(s, "index", "w1", 60) is None
        s.query(Job).update({Job.run_after: datetime.now(UTC) - timedelta(seconds=1)})
        s.commit()
        assert job_queue.claim(s, "index", "w1", 60) is not None


def test_a_job_whose_worker_died_is_taken_again_when_that_is_safe(queue):
    job_queue.submit(remember, "index-me")
    with queue() as s:
        assert job_queue.claim(s, "index", "dead-worker", 60) is not None
        assert job_queue.claim(s, "index", "w2", 60) is None  # its lease is still good: hands off
        s.query(Job).update({Job.locked_until: datetime.now(UTC) - timedelta(seconds=1)})  # the worker stopped renewing
        s.commit()
        job = job_queue.claim(s, "index", "w2", 60)
        assert job is not None and job.attempts == 2 and job.locked_by == "w2"
        assert job_queue.run(s, job, "w2") == "done"
    assert ran == [("index-me",)]


def test_a_job_that_may_already_have_posted_is_not_run_twice(queue):
    job_queue.submit(post_once, "review")
    with queue() as s:
        job_queue.claim(s, "automation", "dead-worker", 60)
        s.query(Job).update({Job.locked_until: datetime.now(UTC) - timedelta(seconds=1)})
        s.commit()
        job = job_queue.claim(s, "automation", "w2", 60)
        assert job_queue.run(s, job, "w2") == "given up"
    assert ran == []
    [row] = _rows(queue)
    assert row.status == "failed" and "not safe" in row.error


def test_a_job_that_keeps_killing_its_worker_is_given_up(queue):
    job_queue.submit(remember, "poison")
    with queue() as s:
        for _ in range(job_queue.MAX_ATTEMPTS + 1):
            s.query(Job).update({Job.locked_until: datetime.now(UTC) - timedelta(seconds=1)})
            s.commit()
            job = job_queue.claim(s, "index", "w", 60)
        assert job is not None and job.attempts == job_queue.MAX_ATTEMPTS + 1
        assert job_queue.run(s, job, "w") == "given up"
    assert ran == []


def test_a_failure_stays_visible_on_the_row_and_in_the_log_without_secrets(queue, caplog):
    job_queue.submit(explode)
    with queue() as s:
        job = job_queue.claim(s, "index", "w", 60)
        assert job_queue.run(s, job, "w") == "failed"
    [row] = _rows(queue)
    assert row.status == "failed" and "boom" in row.error and "ghp_abcdefghij" not in row.error
    assert "boom" in caplog.text and "ghp_abcdefghij" not in caplog.text


def test_the_heartbeat_keeps_a_long_job_and_drops_old_failures(queue):
    job_queue.submit(remember, "long")
    job_queue.submit(explode)
    with queue() as s:
        long = job_queue.claim(s, "index", "w", 1)
        bad = job_queue.claim(s, "index", "w", 1)
        long_id, bad_id = long.id, bad.id
        job_queue.run(s, bad, "w")
        s.query(Job).filter(Job.id == bad_id).update({Job.finished_at: datetime.now(UTC) - timedelta(days=8)})
        s.commit()
        job_queue.heartbeat(s, "w", 600)
        s.expire_all()
        assert s.query(Job).filter(Job.id == bad_id).count() == 0
        until = s.get(Job, long_id).locked_until
        until = until if until.tzinfo else until.replace(tzinfo=UTC)
        assert until > datetime.now(UTC) + timedelta(seconds=500)


def test_only_marked_functions_and_plain_arguments_can_be_queued(queue):
    with pytest.raises(ValueError, match="not marked"):
        job_queue.submit(not_a_task)
    with pytest.raises(TypeError):
        job_queue.submit(remember, object())
    assert _rows(queue) == []


def test_tests_and_inline_mode_still_run_the_work_in_the_caller(monkeypatch):
    monkeypatch.setenv("REPOLENS_RUN_JOBS_INLINE", "true")
    config.get_settings.cache_clear()
    ran.clear()
    assert job_queue.submit(remember, "inline") is None
    assert ran == [("inline",)]


def test_an_investigation_still_queued_survives_a_restart_and_an_orphan_does_not(queue):
    with queue() as s:
        org = Organization(name="Acme")
        s.add(org)
        s.flush()
        user = User(org_id=org.id, email="a@acme.io", password_hash="x")
        s.add(user)
        s.flush()
        old = datetime.now(UTC) - timedelta(hours=1)
        kept = Investigation(org_id=org.id, created_by=user.id, query="why", repo_ids=[], title="kept", timeline=[])
        lost = Investigation(org_id=org.id, created_by=user.id, query="why", repo_ids=[], title="lost", timeline=[])
        kept.created_at = lost.created_at = old
        s.add_all([kept, lost])
        s.commit()
        kept_id, lost_id = kept.id, lost.id
    investigations.submit(kept_id)  # queued in the table; `lost` was queued in an old version's memory
    with queue() as s:
        assert investigations.reap_stuck(s, restart=True) == 1
        assert s.get(Investigation, kept_id).status == "queued"
        assert s.get(Investigation, lost_id).status == "failed"


def test_everything_the_code_queues_is_marked_as_a_task():
    """Tests run background work inline, so a function queued but not marked would only fail in production."""
    import re
    from pathlib import Path

    import repolens

    job_queue.load_tasks()
    names = {n.rsplit(".", 1)[1] for n in job_queue._tasks}
    root = Path(repolens.__file__).parent
    queued = set()
    for f in root.rglob("*.py"):
        for m in re.finditer(r"\b(?:job_queue\.submit|_submit)\(\s*(?:[\w]+\.)*(\w+)\s*,", f.read_text()):
            queued.add(m.group(1))
    assert queued, "found no callers"
    assert queued - {"fn"} <= names, queued - names
    for want in (
        "repolens.api.repos._run_index",
        "repolens.api.repos._retry_index",
        "repolens.api.github.run_sync",
        "repolens.services.investigations.run_investigation",
        "repolens.services.automations.work",
        "repolens.services.automations.work_pr",
        "repolens.services.agent_commands.work_ask",
        "repolens.services.agent_triggers.on_index",
        "repolens.services.wiki_import.run_source_sync",
    ):
        assert want in job_queue._tasks, want
    assert not job_queue._tasks["repolens.services.automations.work_pr"].recover
