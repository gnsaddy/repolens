from datetime import UTC, datetime

from fastapi import APIRouter, Depends, HTTPException, Response
from sqlalchemy import select
from sqlalchemy.orm import Session

from ..db import get_db
from ..deps import Principal, current_principal
from ..models import FixProposal, Investigation, Repository
from ..schemas import FixDecisionIn
from ..services import fixes
from ..services.access import scope_for
from ..services.github import GitHubError
from ..services.policy import authorize, authorize_agent_action
from .github import make_client, resolve_gh_repo
from .investigations import get_inv

router = APIRouter(tags=["fixes"])


def _target_public(db: Session, p: Principal, f: FixProposal) -> bool | None:
    """Whether the GitHub repository a pending fix would be opened against is public; None when it cannot be told."""
    if f.status != "pending":
        return None
    try:
        repo = db.get(Repository, f.repo_id)
        gh_repo = resolve_gh_repo(repo, None) if repo else None
        return make_client(db, p.org_id).is_public(gh_repo) if gh_repo else None
    except Exception:  # no token, GitHub down, rate limit: unknown, never an error on a read
        return None


def _view(f: FixProposal, target_public: bool | None = None) -> dict:
    return {
        "id": f.id,
        "investigation_id": f.investigation_id,
        "repo_id": f.repo_id,
        "title": f.title,
        "rationale": f.rationale,
        "files": sorted({e["path"] for e in f.edits}),
        "diff": f.diff,
        "checks": f.checks,
        "tests": f.tests,
        "drafted_by": f.drafted_by,
        "model": f.model,
        "status": f.status,
        "result": f.result,
        "pr_url": f.pr_url,
        "created_at": f.created_at,
        "decided_at": f.decided_at,
        "target_public": target_public,
        "risk": f.checks.get("risk") if isinstance(f.checks, dict) else None,
    }


def _get(db: Session, p: Principal, fix_id: str) -> FixProposal:
    f = db.get(FixProposal, fix_id)
    if f is None or f.org_id != p.org_id:
        raise HTTPException(404, "Fix not found")
    get_inv(db, p, f.investigation_id)  # whoever cannot see the investigation cannot see its fixes
    return f


@router.post("/api/investigations/{inv_id}/fix-proposals", status_code=201)
def propose(inv_id: str, p: Principal = Depends(current_principal), db: Session = Depends(get_db)):
    inv = get_inv(db, p, inv_id)
    authorize(db, p, "fix.propose", inv.id)
    try:
        f = fixes.propose(db, p.user_id, inv)
        return _view(f, _target_public(db, p, f))
    except fixes.FixError as e:
        raise HTTPException(422, str(e)) from None


@router.get("/api/investigations/{inv_id}/fix-proposals")
def for_investigation(inv_id: str, p: Principal = Depends(current_principal), db: Session = Depends(get_db)):
    inv = get_inv(db, p, inv_id)
    rows = db.scalars(
        select(FixProposal).where(FixProposal.investigation_id == inv.id).order_by(FixProposal.created_at.desc())
    )
    return [_view(f, _target_public(db, p, f)) for f in rows]


@router.get("/api/fix-proposals/{fix_id}")
def read(fix_id: str, p: Principal = Depends(current_principal), db: Session = Depends(get_db)):
    f = _get(db, p, fix_id)
    return _view(f, _target_public(db, p, f))


@router.get("/api/fix-proposals/{fix_id}/patch")
def patch(fix_id: str, p: Principal = Depends(current_principal), db: Session = Depends(get_db)):
    f = _get(db, p, fix_id)
    return Response(
        f.diff,
        media_type="text/x-diff",
        headers={
            "Content-Disposition": f'attachment; filename="repolens-fix-{f.id[:8]}.patch"',
            "X-Content-Type-Options": "nosniff",
        },
    )


@router.get("/api/fix-proposals/{fix_id}/preflight")
def preflight(fix_id: str, p: Principal = Depends(current_principal), db: Session = Depends(get_db)):
    """What approving would do on GitHub and whether the saved token can do it, found without changing anything:
    the repository, whether it is public, whether the token can push, and the branch that would be made."""
    f = _get(db, p, fix_id)
    authorize(db, p, "fix.decide", f.id, decision="preflight")
    repo = db.get(Repository, f.repo_id)
    if repo is None or not scope_for(db, p).can(repo.id):
        raise HTTPException(404, "Repository not found")
    gh_repo = resolve_gh_repo(repo, None)
    if not gh_repo:
        return {
            "github": False,
            "message": "This repository is not on GitHub. Download the patch and apply it yourself.",
        }
    out: dict = {
        "github": True,
        "repo": gh_repo,
        "branch": f"repolens/fix-{f.id[:8]}",
        "files": sorted({e["path"] for e in f.edits}),
    }
    try:
        client = make_client(db, p.org_id)
        out.update(client.repo_access(gh_repo))
        out["token_user"] = str(client.whoami().get("login") or "")
    except HTTPException:
        out["message"] = "GitHub is not connected. Connect it under Settings, or download the patch."
    except GitHubError as e:
        out["message"] = f"GitHub could not be checked: {e}"
    return out


@router.post("/api/fix-proposals/{fix_id}/decision")
def decide(fix_id: str, body: FixDecisionIn, p: Principal = Depends(current_principal), db: Session = Depends(get_db)):
    """Reject a fix, or approve it and open a draft pull request. Nothing is merged; a person reviews the pull request."""
    f = _get(db, p, fix_id)
    authorize(db, p, "fix.decide", f.id, decision=body.decision)
    if f.status not in ("pending", "failed"):  # a failed one can be tried again; the others are decided
        raise HTTPException(409, f"This fix was already {f.status}")
    if body.decision == "reject":
        f.decided_at = datetime.now(UTC)
        f.status = "rejected"
        db.commit()
        return _view(f)
    repo = db.get(Repository, f.repo_id)
    if repo is None or not scope_for(db, p).can(repo.id):
        raise HTTPException(404, "Repository not found")
    gh_repo = resolve_gh_repo(repo, None)
    if not gh_repo:
        raise HTTPException(400, "This repository is not on GitHub. Download the patch and apply it yourself.")
    client = make_client(db, p.org_id)
    try:
        access = client.repo_access(gh_repo)
    except GitHubError:
        access = {"public": None, "push": None}
    public = access["public"]
    if access["push"] is False:
        raise HTTPException(
            409,
            f"The saved GitHub token can read {gh_repo} but cannot push to it, so nothing was changed. Give it "
            "Contents and Pull requests: Read and write on this repository (or the repo scope), or download the patch.",
        )
    if public and not body.confirm_public:
        raise HTTPException(
            409,
            f"{gh_repo} is a public repository: the branch, the code change and this explanation would be visible to "
            "everyone. Read them again and confirm explicitly (confirm_public) to continue.",
        )
    authorize_agent_action(db, p, fixes.pull_request_risk(db, f, public), f.id)
    f.decided_at = datetime.now(UTC)
    f.result = ""
    inv = db.get(Investigation, f.investigation_id)
    try:
        f.pr_url = fixes.open_pull_request(db, f, client, gh_repo, inv.title if inv else "")
        f.status, f.result = "approved", "Draft pull request opened"
    except (fixes.FixError, GitHubError) as e:
        f.status, f.result = "failed", str(e)[:500]
        db.commit()
        raise HTTPException(409 if isinstance(e, fixes.FixError) else 502, f.result) from None
    db.commit()
    return _view(f)
