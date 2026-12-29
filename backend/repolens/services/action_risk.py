"""How risky one action of the agent is, and what should happen to it: allow it, have a person approve it, or block it.

Every action the agent can take is listed in `policy.AGENT_ACTIONS` with what it can do: whether it writes anything,
how far it reaches (0, only RepoLens, to 1, people outside the workspace) and how hard it is to undo (0, a click,
to 1, never). `assess` adds what this one action touches and says, and scores three things:

* **sensitivity:** the files it reads or changes. A file that holds secrets is the most sensitive, then the files
  that tell AI agents what to do, CI pipelines, then auth, payments and migrations, then configuration.
* **blast radius:** how far the action reaches, how many files it changes, how much other code depends on them, and
  whether the repository is public.
* **reversibility:** how hard it is to take back.

The score is 100 x (0.45 sensitivity + 0.30 blast radius + 0.25 reversibility). Reading is allowed unless it opens
a file that holds secrets. Writing is allowed only when it stays inside RepoLens and scores low; anything that
reaches outside RepoLens, or scores 40 or more, waits for a person (in the Agent inbox, or on the fix), and some
need an admin. Text that holds a secret, a write to a file that holds secrets, an action that is not listed, or a
score of 85 or more, is blocked. Nothing here calls a model; the same input always gets the same answer.
"""

import re
from dataclasses import asdict, dataclass, field

from ..security import redact_stored
from . import risk

APPROVE_AT = 40
ADMIN_AT = 60
BLOCK_AT = 85

SECRET_FILE = re.compile(
    r"(^|/)(\.env(\.[\w.-]+)?|\.npmrc|\.pypirc|\.netrc|\.git-credentials|\.htpasswd|id_(rsa|dsa|ecdsa|ed25519)"
    r"|credentials(\.json)?|secrets?\.(ya?ml|json|toml|env))$|\.(pem|key|p12|pfx|jks|keystore|kdbx)$",
    re.I,
)
EXAMPLE_FILE = re.compile(r"\.(example|sample|template|dist)$|(^|/)\.env\.(example|sample|template)$", re.I)
AGENT_SETUP = re.compile(
    r"(^|/)(claude(\.local)?\.md|agents\.md|gemini\.md|\.cursorrules|\.windsurfrules|\.mcp\.json)$"
    r"|(^|/)\.(claude|cursor|windsurf|roo|gemini)/|(^|/)\.github/(copilot-instructions\.md|prompts/|instructions/)",
    re.I,
)
PIPELINE = re.compile(
    r"(^|/)\.github/workflows/|(^|/)\.gitlab-ci\.ya?ml$|jenkinsfile$|(^|/)\.circleci/|azure-pipelines\.ya?ml$"
    r"|bitbucket-pipelines\.ya?ml$|(^|/)\.buildkite/",
    re.I,
)
_MENTION = re.compile(r"(?<![\w@])@[A-Za-z0-9][\w-]*(?:/[\w-]+)?")


@dataclass
class Assessment:
    action: str
    decision: str  # allow | approve | block
    score: int  # 0 to 100
    sensitivity: float
    blast_radius: float
    reversibility: float
    needs: str = ""  # approve: who may approve it, member or admin
    reasons: list[str] = field(default_factory=list)

    def as_dict(self) -> dict:
        return asdict(self)


def file_sensitivity(path: str) -> tuple[float, str]:
    """How sensitive a file is to read or change (0 to 1), and the kind of file in a few words."""
    p = path.replace("\\", "/").strip()
    if SECRET_FILE.search(p) and not EXAMPLE_FILE.search(p):
        return 1.0, "a file that holds secrets"
    if AGENT_SETUP.search(p):
        return 0.9, "AI agent setup"
    if PIPELINE.search(p):
        return 0.9, "a CI pipeline"
    if risk.DOC_RE.search(p) or risk.TEST_PATH.search(p):
        return 0.1, ""
    if risk.SENSITIVE_HIGH.search(p):
        return 0.8, "auth, crypto, payments or migrations"
    if risk.SENSITIVE_MED.search(p):
        return 0.5, "configuration, dependencies or deployment"
    return 0.1, ""


def assess(
    action: str,
    files: list[str] | tuple[str, ...] = (),
    text: str = "",
    *,
    public: bool | None = None,
    dependents: int = 0,
) -> Assessment:
    """Score one action and decide what happens to it. `files` are what it reads or changes, `text` what it would
    write (a comment, a pull request body), `public` whether the repository is public, `dependents` how many places
    in the code use what it changes."""
    from .policy import AGENT_ACTIONS

    kind = AGENT_ACTIONS.get(action)
    if kind is None:
        return Assessment(action, "block", 100, 1.0, 1.0, 1.0, reasons=["it is not an action the agent may take"])
    reasons: list[str] = []
    sens, worst = 0.0, ""
    for f in files:
        s, what = file_sensitivity(f)
        if s > sens:
            sens, worst = s, f
        if what and len(reasons) < 4:
            reasons.append(f"{'reads' if not kind['writes'] else 'changes'} {what}: {f}")
    secret_file = bool(worst) and file_sensitivity(worst)[0] >= 1.0
    secret_text = bool(text) and redact_stored(text)[1] > 0
    if secret_text:
        sens = 1.0
        reasons.insert(0, "the text holds what looks like a secret")

    if not kind["writes"]:
        score = round(100 * 0.45 * sens)
        if secret_file:
            return Assessment(action, "block", score, sens, 0.0, 0.0, reasons=reasons[:5])
        return Assessment(action, "allow", score, sens, 0.0, 0.0, reasons=reasons[:5])

    mentions = len(set(_MENTION.findall(text))) if text else 0
    blast = float(kind["reach"])
    if len(files) > 1:
        blast += min(0.2, 0.03 * (len(files) - 1))
    if dependents:
        blast += min(0.3, 0.015 * dependents)
        reasons.append(f"{dependents} place(s) in the code use what it changes")
    if public:
        blast += 0.2
        reasons.append("the repository is public, so anyone can see it")
    if mentions > 3:
        blast += min(0.2, 0.03 * mentions)
        reasons.append(f"it mentions {mentions} people or teams, who are notified")
    blast = min(1.0, blast)
    undo = float(kind["undo"])
    score = round(100 * (0.45 * sens + 0.30 * blast + 0.25 * undo))

    if secret_text or secret_file or score >= BLOCK_AT:
        if not secret_text and not secret_file:
            reasons.insert(0, f"its risk score is {score}, at or above {BLOCK_AT}")
        return Assessment(action, "block", score, sens, blast, undo, reasons=reasons[:5])
    outside = kind["reach"] >= 0.5
    if outside or score >= APPROVE_AT:
        needs = "admin" if score >= ADMIN_AT or sens >= 0.9 else str(kind.get("approver", "member"))
        if outside:
            reasons.append("it reaches people outside RepoLens")
        return Assessment(action, "approve", score, sens, blast, undo, needs, reasons[:5])
    return Assessment(action, "allow", score, sens, blast, undo, reasons=reasons[:5])


def explain(a: Assessment) -> str:
    """One sentence for a person: what was decided and the main reason."""
    why = a.reasons[0] if a.reasons else "nothing it touches is sensitive"
    if a.decision == "block":
        return f"Blocked (risk {a.score}): {why}."
    if a.decision == "approve":
        who = "an admin" if a.needs == "admin" else "a person"
        return f"Needs {who} to approve it (risk {a.score}): {why}."
    return f"Allowed (risk {a.score})."
