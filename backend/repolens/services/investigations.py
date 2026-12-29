"""Investigation lifecycle: create, run (background), persist, and record memory."""

import logging
from datetime import UTC, datetime, timedelta

from sqlalchemy import select
from sqlalchemy.orm import Session

from ..agents.workflow import Ctx, Features, run_workflow
from ..config import get_settings
from ..db import session_factory
from ..models import Hypothesis, Investigation, MemoryEntry
from . import agent_context, job_queue, llm_router
from .access import repo_ids_in_evidence, scope_for_user_id
from .embeddings import Embedder
from .llm import LLMClient

log = logging.getLogger("repolens.investigations")


def create_investigation(
    db: Session,
    org_id: str,
    user_id: str,
    query: str,
    repo_ids: list[str],
    title: str | None = None,
    jira_issue_key: str | None = None,
) -> Investigation:
    inv = Investigation(
        org_id=org_id,
        created_by=user_id,
        query=query,
        repo_ids=repo_ids,
        title=(title or query.strip().splitlines()[0])[:200],
        jira_issue_key=jira_issue_key,
        timeline=[],
    )
    db.add(inv)
    db.commit()
    return inv


def submit(inv_id: str) -> None:
    job_queue.submit(run_investigation, inv_id, key=f"investigation:{inv_id}")


def reap_stuck(db: Session, restart: bool = False) -> int:
    """Mark runs that can no longer finish as failed. After a restart, a run with no job left in the queue is dead
    (it was queued by an older version that kept work in memory); a run whose job is still queued or held survives the
    restart and goes on. While running, a run is stuck once it is well past the time limit (a hung provider call)."""
    limit = get_settings().investigation_timeout_s
    grace = 120 if restart else max(limit * 2, 600)
    cutoff = datetime.now(UTC) - timedelta(seconds=grace if limit else 24 * 3600)
    n = 0
    queued = job_queue.live_keys(db, "investigation:") if restart else set()
    for inv in db.scalars(select(Investigation).where(Investigation.status.in_(("queued", "running")))):
        if f"investigation:{inv.id}" in queued:
            continue
        started = inv.created_at if inv.created_at.tzinfo else inv.created_at.replace(tzinfo=UTC)
        if started < cutoff:
            inv.status = "failed"
            inv.error = (
                "Interrupted by a restart before it finished. Run it again."
                if restart
                else f"Did not finish within {limit} s and was stopped. Run it again."
            )
            inv.finished_at = datetime.now(UTC)
            n += 1
    if n:
        db.commit()
    return n


def rerun(db: Session, inv: Investigation) -> None:
    """Start a failed investigation again from scratch."""
    inv.status, inv.error, inv.timeline, inv.finished_at = "queued", None, [], None
    db.commit()
    submit(inv.id)


@job_queue.task("rca")
def run_investigation(inv_id: str, features: Features | None = None) -> None:
    db = session_factory()()
    try:
        inv = db.get(Investigation, inv_id)
        if inv is None:
            return
        if inv.status == "running":  # its worker stopped part way through: start again from scratch
            inv.timeline = []
        inv.status = "running"
        db.commit()
        started = datetime.now(UTC)
        # The run is confined to what its creator may see *now* (a revoked grant takes effect immediately).
        scope = scope_for_user_id(db, inv.created_by)
        repo_ids = [r for r in inv.repo_ids if scope.can(r)] if inv.repo_ids else scope.resolve(None)
        if inv.repo_ids and not repo_ids:
            raise PermissionError("none of the selected repositories are accessible")

        limit = get_settings().investigation_timeout_s

        def on_step(node: str, agent: str, summary: str, ms: int) -> None:
            if limit and (datetime.now(UTC) - started).total_seconds() > limit:
                raise TimeoutError(f"The investigation took longer than {limit} s and was stopped")
            fresh = db.get(Investigation, inv_id)
            fresh.timeline = [
                *fresh.timeline,
                {
                    "step": node,
                    "agent": agent,
                    "summary": summary,
                    "duration_ms": ms,
                    "at": datetime.now(UTC).isoformat(),
                },
            ]
            db.commit()

        ctx = Ctx(
            db=db,
            org_id=inv.org_id,
            investigation_id=inv.id,
            llm=LLMClient(db, inv.org_id, "rca", inv.id, inv.jira_issue_key),
            embedder=Embedder(db),
            on_step=on_step,
            jira_issue_key=inv.jira_issue_key,
            features=features or Features(),
            scope=scope,
            explorer=llm_router.explorer_enabled(db, inv.org_id),
        )
        state = run_workflow(ctx, inv.query, repo_ids)
        inv = db.get(Investigation, inv_id)
        hyps = state.get("hypotheses", [])
        for h in hyps:
            inv.hypotheses.append(
                Hypothesis(
                    rank=h["rank"],
                    title=h["title"],
                    explanation=h["explanation"],
                    confidence=h["confidence"],
                    status=h["status"],
                    evidence=h["evidence"],
                )
            )
        narrative = state.get("narrative", {})
        inv.confidence = hyps[0]["confidence"] if hyps else 0.0
        inv.root_cause = narrative.get("root_cause", "")
        inv.suggested_fix = narrative.get("suggested_fix", "")
        inv.report_md = state.get("report_md", "")
        inv.verification = state.get("verification", {})
        inv.cache_hit = bool(state.get("cache_hit"))
        inv.evidence = {
            "plan": state.get("plan", []),
            "memory": state.get("memory", []),
            "callers": state.get("callers", []),
            "llm_used": state.get("llm_used", False),
            **({"explorer": state["explored"]} if state.get("explored") else {}),
            "duration_s": round((datetime.now(UTC) - started).total_seconds(), 2),
        }
        inv.status = "completed"
        inv.finished_at = datetime.now(UTC)
        db.commit()
        agent_context.publish(db, inv.org_id, inv.id, agent_context.digest_of(inv))
        _tell_agent(db, inv)
        if (features or Features()).memory:
            _remember(db, inv)
    except Exception as e:
        log.exception("investigation %s failed", inv_id)
        db.rollback()
        inv = db.get(Investigation, inv_id)
        if inv:
            inv.status = "failed"
            inv.error = f"{type(e).__name__}: {e}"[:1000]
            inv.finished_at = datetime.now(UTC)
            db.commit()
            _tell_agent(db, inv)
    finally:
        db.close()


def _tell_agent(db: Session, inv: Investigation) -> None:
    """An investigation the agent started has finished: let it fill in the comment that was waiting for it."""
    if inv.source != "ci_auto":
        return
    try:
        from . import agent_triggers

        agent_triggers.on_investigation_done(db, inv)
    except Exception:  # a side effect must never turn a finished investigation into a failed one
        log.exception("could not update the agent's draft for investigation %s", inv.id)


def _remember(db: Session, inv: Investigation) -> None:
    """Persist a reusable incident summary (unverified until a human confirms it)."""
    if not inv.root_cause:
        return
    summary = f"{inv.title}\nRoot cause (unconfirmed): {inv.root_cause}\nFix: {inv.suggested_fix}"
    emb = Embedder(db).embed([summary])[0]
    db.add(
        MemoryEntry(
            org_id=inv.org_id,
            kind="incident",
            source_id=inv.id,
            title=inv.title[:300],
            summary=summary,
            verified=False,
            scope_repo_ids=sorted(repo_ids_in_evidence(inv)),  # who may recall this later
            embedding=emb,
        )
    )
    db.commit()
