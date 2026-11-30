"""Why a check for changes failed, in words a person can act on, and never with a credential in them."""

import re
from urllib.parse import urlparse

from ..security import redact_secrets, redact_stored

_URL_USERINFO = re.compile(r"(\b[a-z][a-z0-9+.-]*://)[^/\s'\"]*@", re.I)  # https://user:token@host
_URL_QUERY = re.compile(r"(\b[a-z][a-z0-9+.-]*://[^\s'\"?#]*)[?#][^\s'\"]*", re.I)  # ?access_token=...
_AUTH_HEADER = re.compile(r"(?i)\b(authorization\s*:\s*)(?:(?:basic|bearer|token)\s+)?[^\s'\"]+")


def safe_detail(error: str, limit: int = 200) -> str:
    """The most telling line of what git said, without credentials."""
    lines = [ln.strip() for ln in error.splitlines() if ln.strip()]
    line = next((ln for ln in lines if ln.startswith(("fatal:", "error:", "remote:"))), lines[-1] if lines else "")
    line = _URL_QUERY.sub(r"\1", _URL_USERINFO.sub(r"\1", line))
    line = _AUTH_HEADER.sub(r"\1[REDACTED]", line)
    return redact_secrets(redact_stored(line)[0])[:limit]


def _host(url: str) -> str:
    if url.startswith("git@"):
        return url[len("git@") :].split(":", 1)[0]
    return urlparse(url).hostname or ""


def explain(error: str, source: str, url: str, branch: str = "", token_sent: bool = False) -> str:
    """A plain reason for a failed check. Only the host (or a local path) is repeated from the address."""
    low = error.lower()

    def has(*needles: str) -> bool:
        return any(n in low for n in needles)

    if source == "local":
        if has("cannot change to"):
            return (
                f"The folder {url} does not exist on this server. Check the path. If RepoLens runs in Docker, "
                "the folder must also be mounted into the container."
            )
        if has("dubious ownership"):
            return (
                f"Git will not read the folder {url} because another user owns it. Add it to the "
                "safe.directory setting of the user that runs RepoLens."
            )
        if has("not a git repository"):
            return f"The folder {url} is no longer a git repository."
        if has("unknown revision", "ambiguous argument", "needed a single revision"):
            name = branch or "HEAD"
            return f"The branch {name} was not found in the folder {url}. It may have been renamed or deleted."
        if has("permission denied"):
            return f"The server is not allowed to read the folder {url}. Check its file permissions."
    host = _host(url) or "the repository host"
    if has("host key verification failed"):
        return f"The server does not trust the SSH key of {host} yet. Add it to the known hosts file of the server."
    if has("permission denied (publickey"):
        return (
            f"{host} refused the SSH key of this server. Give the key of the user that runs RepoLens access to the "
            "repository."
        )
    if has(
        "could not read username",
        "could not read password",
        "terminal prompts disabled",
        "authentication failed",
        "invalid username or password",
        "access denied",
        "returned error: 401",
        "returned error: 403",
    ):
        if token_sent:
            return (
                f"The saved access token for {host} was rejected. It may have expired, been revoked or have no access "
                "to this repository. The saved token is sent even for a public repository. Connect the account again "
                "under Settings."
            )
        return (
            f"{host} asked for a sign in and there is no saved token for it. Connect GitHub or Bitbucket under "
            "Settings. Also check the address, because a host can answer this way for a repository that does not exist."
        )
    if re.search(r"repository\b[^\n]{0,300}not found|returned error: 404|does not appear to be a git", low):
        return (
            f"The repository was not found on {host}. Check the address, and that the account used by RepoLens can "
            "see it."
        )
    if has(
        "could not resolve host",
        "failed to connect",
        "could not connect",
        "connection refused",
        "connection reset",
        "connection timed out",
        "network is unreachable",
    ):
        return f"The server could not connect to {host}. Check the address and the network of the server."
    if has("timed out"):
        return "The check took too long and was stopped. The next check tries again."
    if has("certificate"):
        return f"The security certificate of {host} could not be verified."
    return f"Git reported: {safe_detail(error) or 'an unknown error'}"
