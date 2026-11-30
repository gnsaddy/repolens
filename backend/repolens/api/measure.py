from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel, Field
from sqlalchemy import or_, select
from sqlalchemy.orm import Session

from ..config import get_settings
from ..db import get_db
from ..deps import Principal, current_principal
from ..models import EvalRun, Repository
from ..services import measure as svc
from ..services import search_models
from ..services.access import scope_for
from ..services.policy import authorize

router = APIRouter(prefix="/api/repositories", tags=["measure"])


class MeasureIn(BaseModel):
    cases: int = Field(10, ge=3, le=svc.MAX_CASES)


def _repo(db: Session, p: Principal, repo_id: str) -> Repository:
    repo = db.get(Repository, repo_id)
    if repo is None or repo.org_id != p.org_id or not scope_for(db, p).can(repo.id):
        raise HTTPException(404, "Repository not found")
    return repo


def _view(r: EvalRun) -> dict:
    return {
        "id": r.id,
        "status": r.status,
        "cases": r.cases,
        "result": r.result or None,
        "error": r.error,
        "started_at": r.started_at,
        "finished_at": r.finished_at,
    }


@router.post("/{repo_id}/measure", status_code=202)
def measure(repo_id: str, body: MeasureIn, p: Principal = Depends(current_principal), db: Session = Depends(get_db)):
    """Test how well RepoLens finds the files behind this repository's own past bug fixes."""
    repo = _repo(db, p, repo_id)
    if repo.source == "docs":
        raise HTTPException(400, "Only code repositories have a bug-fix history to measure")
    authorize(db, p, "repo.measure", repo.name, cases=body.cases)
    if svc.running(db, p.org_id):
        raise HTTPException(409, "A measurement is already running. Wait for it to finish.")
    try:
        run = svc.start(db, p.org_id, p.user_id, repo, body.cases, get_settings().run_jobs_inline)
    except ValueError as e:
        raise HTTPException(409, str(e)) from None
    return _view(run)


@router.get("/{repo_id}/measure")
def history(
    repo_id: str,
    limit: int = Query(5, ge=1, le=20),
    p: Principal = Depends(current_principal),
    db: Session = Depends(get_db),
):
    repo = _repo(db, p, repo_id)
    svc.running(db, p.org_id)  # settles runs that were interrupted
    measures = or_(EvalRun.kind.is_(None), EvalRun.kind == "measure")  # comparisons have their own list
    rows = db.scalars(
        select(EvalRun).where(EvalRun.repo_id == repo.id, measures).order_by(EvalRun.started_at.desc()).limit(limit)
    )
    return {"items": [_view(r) for r in rows], "can_run": svc.checkout_path(repo) is not None and repo.source != "docs"}


class CompareIn(BaseModel):
    base_url: str = Field(min_length=1, max_length=500)
    model: str = Field(min_length=1, max_length=100, pattern=r"^[\w.:/\-]+$")
    cases: int = Field(10, ge=3, le=svc.MAX_CASES)


@router.post("/{repo_id}/measure/compare", status_code=202)
def compare(repo_id: str, body: CompareIn, p: Principal = Depends(current_principal), db: Session = Depends(get_db)):
    """Run this repository's past bug fixes with the search model in use and with a local one, and compare. The live
    index is not touched. Admins only: the repository's code is sent to the model server."""
    authorize(db, p, "llm.test", f"compare-{body.model}")
    repo = _repo(db, p, repo_id)
    if repo.source == "docs":
        raise HTTPException(400, "Only code repositories have a bug-fix history to measure")
    authorize(db, p, "repo.measure", repo.name, cases=body.cases, compare=body.model)
    if svc.running(db, p.org_id):
        raise HTTPException(409, "A measurement is already running. Wait for it to finish.")
    try:
        choice = search_models.probe(body.base_url, body.model)
        run = svc.start_compare(db, p.org_id, p.user_id, repo, body.cases, choice, get_settings().run_jobs_inline)
    except search_models.SearchModelError as e:
        raise HTTPException(400, str(e)) from None
    except ValueError as e:
        raise HTTPException(409, str(e)) from None
    return _view(run)


@router.get("/{repo_id}/measure/compare")
def compare_history(
    repo_id: str,
    limit: int = Query(3, ge=1, le=20),
    p: Principal = Depends(current_principal),
    db: Session = Depends(get_db),
):
    if p.role != "admin":
        raise HTTPException(403, "Only admins can see model comparisons")
    repo = _repo(db, p, repo_id)
    svc.running(db, p.org_id)  # settles runs that were interrupted
    rows = db.scalars(
        select(EvalRun)
        .where(EvalRun.repo_id == repo.id, EvalRun.kind == "compare")
        .order_by(EvalRun.started_at.desc())
        .limit(limit)
    )
    return {"items": [_view(r) for r in rows], "can_run": svc.checkout_path(repo) is not None and repo.source != "docs"}
