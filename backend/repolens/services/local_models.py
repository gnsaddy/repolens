"""Language models that run on your own hardware (Ollama, LM Studio, vLLM, llama.cpp and anything else that speaks
the OpenAI chat protocol): which addresses count as local, when no key is needed, which addresses a production server
may call, and a check that the server reads a long prompt instead of silently cutting it."""

import ipaddress
import secrets
from urllib.parse import urlparse

from ..config import get_settings
from .jira import JiraError, validate_base_url

LOCAL_NAMES = ("localhost", "host.docker.internal")
LOCAL_SUFFIXES = (".local", ".internal", ".localhost")
PROBE_LINES = 1200
PROBE_MIN_TOKENS = 6000  # every probe line is at least five tokens in any tokenizer, so fewer than this means a cut


def _ip(host: str) -> ipaddress.IPv4Address | ipaddress.IPv6Address | None:
    try:
        return ipaddress.ip_address(host)
    except ValueError:
        return None


def is_local_url(url: str) -> bool:
    """True for an address on this machine or a private network: loopback and private addresses, `localhost`,
    `host.docker.internal`, `.local` and `.internal` names, and one word names such as a Docker service."""
    host = (urlparse(url or "").hostname or "").lower()
    if not host:
        return False
    ip = _ip(host)
    if ip is not None:
        return (ip.is_loopback or ip.is_private) and not ip.is_link_local
    return host in LOCAL_NAMES or host.endswith(LOCAL_SUFFIXES) or "." not in host


def keyless(provider: str, base_url: str) -> bool:
    """Whether this provider may be used with no key: only an OpenAI compatible server at a local address."""
    return provider == "openai" and is_local_url(base_url)


def _allowed_origins() -> set[tuple[str, int]]:
    out: set[tuple[str, int]] = set()
    for entry in get_settings().local_model_hosts.split(","):
        u = urlparse("//" + entry.strip())
        try:
            if u.hostname:
                out.add((u.hostname.lower(), u.port or 80))
        except ValueError:  # a port that is not a number: the entry allows nothing
            continue
    return out


def validate_model_url(url: str) -> str:
    """The rule for a model server's address. Like every other outside address, except that in production the person
    who runs the server may name local model servers (REPOLENS_LOCAL_MODEL_HOSTS, `host:port` entries); a workspace
    admin cannot add to that list. Link local addresses (cloud metadata services) are never allowed this way."""
    u = urlparse(url)
    try:
        port = u.port or (443 if u.scheme == "https" else 80)
    except ValueError:
        raise JiraError("Base URL has a port that is not a number") from None
    host = (u.hostname or "").lower()
    ip = _ip(host)
    if u.scheme in ("http", "https") and (host, port) in _allowed_origins() and not (ip and ip.is_link_local):
        return url.rstrip("/")
    try:
        return validate_base_url(url)
    except JiraError as e:
        message = str(e).replace("Jira URL", "Base URL")
        if is_local_url(url):
            message += (
                ". To use a model on your own network, the person who runs this server adds "
                f"{host}:{port} to REPOLENS_LOCAL_MODEL_HOSTS"
            )
        raise JiraError(message) from None


def probe_prompt() -> str:
    """A long prompt that no cache has seen, so the token count the server reports is for the whole of it."""
    lines = "\n".join(f"item {i} is ready." for i in range(PROBE_LINES))
    return f"Check {secrets.token_hex(8)}.\n{lines}\nReply with the single word OK."


def context_warning(tokens_read: int) -> str:
    """What to tell the person after the probe; empty when the whole prompt was read."""
    advice = (
        "RepoLens sends long passages of code, and a server may cut them without saying so, which gives poor answers. "
        "Raise the context window (in Ollama set OLLAMA_CONTEXT_LENGTH, for example to 16384, and restart it; in LM "
        "Studio raise the context length when loading the model), then test again."
    )
    if tokens_read <= 0:
        return (
            "The server did not say how much it read, so its context window could not be checked. Make sure it is "
            "at least 16,000 tokens."
        )
    if tokens_read < PROBE_MIN_TOKENS:
        return (
            f"The server read only {tokens_read:,} tokens of a test prompt of more than {PROBE_MIN_TOKENS:,}. {advice}"
        )
    return ""
