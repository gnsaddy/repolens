"""Policy gateway: deny by default, check role + action policy, audit every decision."""

from fastapi import HTTPException, status
from sqlalchemy.orm import Session

from ..deps import Principal, audit
from .action_risk import Assessment, explain

ACTION_MIN_ROLE = {
    "repo.create": "member",
    "repo.index": "member",
    "repo.measure": "member",
    "repo.delete": "admin",
    "investigation.create": "member",
    "investigation.delete": "member",
    "investigation.review": "member",
    "jira.configure": "admin",
    "jira.read": "member",
    "jira.publish": "member",
    "user.create": "admin",
    "user.list": "admin",  # emails, roles and sign-in methods of everyone: only needed to manage who sees a repository
    "collection.create": "member",
    "collection.delete": "admin",
    "document.write": "member",
    "document.delete": "member",
    "llm.configure": "admin",
    "github.configure": "admin",
    "github.sync": "member",
    "llm.test": "admin",
    "risk.assess": "member",
    "repo.access.manage": "admin",
    "wiki.configure": "admin",
    "wiki.import": "admin",
    "sso.configure": "admin",
    "wiki.propose": "member",
    "feedback.give": "viewer",
    "token.create": "viewer",
    "fix.propose": "member",
    "fix.decide": "member",
    "persona.run": "member",  # a review of code by a named specialist; spends tokens
    "feature.draft": "member",  # a feature written by the model for review; nothing is applied
    "risk.preview": "viewer",
    "mcp.read": "viewer",
    "mcp.investigate": "member",
    "wiki.decide": "member",
    "chat.write": "viewer",  # a person's own conversations: private to them, not shared workspace data
    "wiki.publish": "admin",
    "skill.submit": "member",  # an admin's submission is approved at once; a member's waits for review
    "skill.review": "admin",
    "golden.write": "member",
    "golden.run": "member",
    "group.write": "member",  # a saved set of repositories, shared in the workspace
    "group.overview": "member",  # writing an overview uses the model
    "group.ask": "viewer",  # a question about chosen repositories, answered like Ask
    "automation.read": "admin",  # which rules are on and what they started
    "automation.inbox": "admin",  # read, mark and dismiss what the agent made
    "automation.run": "admin",  # try a run again, or review a pull request again, on purpose
    "automation.post": "admin",  # put a drafted comment on a pull request: the only way the agent writes to GitHub
    "automation.configure": "admin",  # lets RepoLens start work by itself; runs as the admin who sets it
}
_RANK = {"viewer": 0, "member": 1, "admin": 2}

# What each action the agent can take is able to do, for `action_risk.assess`: whether it writes anything, how far it
# reaches (0: only RepoLens, 1: people outside the workspace) and how hard it is to undo (0: a click, 1: never). An
# action that is not listed here is blocked.
AGENT_ACTIONS: dict[str, dict] = {
    "code.search": {"writes": False, "reach": 0.0, "undo": 0.0},  # an investigation searches the indexed code
    "code.open": {"writes": False, "reach": 0.0, "undo": 0.0},  # it opens an indexed file
    "code.callers": {"writes": False, "reach": 0.0, "undo": 0.0},  # it looks up who calls a function
    "inbox.draft": {"writes": True, "reach": 0.0, "undo": 0.0},  # a note in the Agent inbox, deleted with a click
    "wiki.proposal": {"writes": True, "reach": 0.1, "undo": 0.1},  # an edit that waits in the wiki proposals
    # a comment on a pull request: people are notified and it may be public; deleting it does not unsend that
    "pull_request.comment": {"writes": True, "reach": 0.6, "undo": 0.5, "approver": "admin"},
    # a draft pull request on a new branch: closing it and deleting the branch undoes most of it
    "pull_request.open": {"writes": True, "reach": 0.5, "undo": 0.3},
}


def authorize(
    db: Session, p: Principal, action: str, target: str = "", extra_check: str | None = None, **detail
) -> None:
    """Raise 403 unless the principal may perform `action`. `extra_check` is a pre-computed denial reason."""
    minimum = ACTION_MIN_ROLE.get(action)
    reason = None
    if minimum is None:
        reason = "unknown action"
    elif _RANK.get(p.role, -1) < _RANK[minimum]:
        reason = f"requires {minimum}"
    elif extra_check:
        reason = extra_check
    if reason:
        audit(db, p, action, target, allowed=False, reason=reason, **detail)
        raise HTTPException(status.HTTP_403_FORBIDDEN, f"Action '{action}' denied: {reason}")
    audit(db, p, action, target, allowed=True, **detail)


def authorize_agent_action(db: Session, p: Principal, a: Assessment, target: str = "") -> None:
    """A person asks for something the agent drafted to be carried out. Raise 403 when its risk blocks it, or when it
    needs an admin and the person is not one; audit the decision with the risk either way."""
    reason = None
    if a.decision == "block":
        reason = explain(a)
    elif a.decision == "approve" and a.needs == "admin" and p.role != "admin":
        reason = f"requires admin: {explain(a)}"
    detail = {"risk": a.score, "decision": a.decision, "reasons": a.reasons[:3]}
    audit(
        db, p, f"agent.{a.action}", target, allowed=reason is None, **({"reason": reason} if reason else {}), **detail
    )
    if reason:
        raise HTTPException(status.HTTP_403_FORBIDDEN, reason)
