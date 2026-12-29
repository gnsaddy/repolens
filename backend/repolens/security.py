import base64
import hashlib
import re
from datetime import UTC, datetime, timedelta

import bcrypt
import jwt
from cryptography.fernet import Fernet, MultiFernet

from .config import get_settings


def hash_password(password: str) -> str:
    return bcrypt.hashpw(password.encode()[:72], bcrypt.gensalt()).decode()


def secrets_random_password() -> str:
    """A password nobody knows, for an account that will set its own through an invitation link."""
    import secrets

    return secrets.token_urlsafe(32)


def verify_password(password: str, hashed: str) -> bool:
    try:
        return bcrypt.checkpw(password.encode()[:72], hashed.encode())
    except ValueError:
        return False


def create_token(user_id: str, org_id: str, role: str, sid: str | None = None) -> str:
    s = get_settings()
    now = datetime.now(UTC)
    payload = {
        "sub": user_id,
        "org": org_id,
        "role": role,
        "iat": now,
        "exp": now + timedelta(minutes=s.jwt_ttl_minutes),
    }
    if sid:
        payload["sid"] = sid
    return jwt.encode(payload, s.jwt_secret, algorithm="HS256")


def decode_token(token: str) -> dict:
    return jwt.decode(token, get_settings().jwt_secret, algorithms=["HS256"])


LEGACY_DEV_JWT_SECRET = "dev-insecure-change-me"  # the old built-in default, which dev databases were encrypted with


def _derived_key(secret: str) -> Fernet:
    return Fernet(base64.urlsafe_b64encode(hashlib.sha256(secret.encode()).digest()))


def _fernet() -> MultiFernet:
    """Encrypts with REPOLENS_SECRET_KEY. Decryption also tries the key that older versions derived from the sign-in
    secret, so connections saved before the two were separated still work (see secret_key_legacy_fallback)."""
    s = get_settings()
    keys: list[Fernet] = []
    if s.secret_key:
        keys.append(Fernet(s.secret_key.encode()))
    elif s.env != "dev":
        raise RuntimeError("REPOLENS_SECRET_KEY must be set outside dev")
    legacy = s.secret_key_legacy_fallback or s.env == "dev"
    if s.jwt_secret and (legacy or not keys):
        keys.append(_derived_key(s.jwt_secret))
    if legacy:  # a Compose install that ran with the old defaults (dev mode, built-in secret) before upgrading
        keys.append(_derived_key(LEGACY_DEV_JWT_SECRET))
    if legacy and s._replaced_jwt_secret:  # the example value an older .env.example shipped with
        keys.append(_derived_key(s._replaced_jwt_secret))
    return MultiFernet(keys)


def encrypt_secret(value: str) -> str:
    return _fernet().encrypt(value.encode()).decode()


def decrypt_secret(token: str) -> str:
    return _fernet().decrypt(token.encode()).decode()


_SECRET_PATTERNS = None


def redact_secrets(text: str) -> str:
    """Strip likely credentials before text goes into logs or LLM prompts."""
    import re

    global _SECRET_PATTERNS
    if _SECRET_PATTERNS is None:
        _SECRET_PATTERNS = [
            re.compile(r"(?i)(api[_-]?key|secret|token|passwd|password)(\s*[:=]\s*)(['\"]?)[^\s'\"]{6,}\3"),
            re.compile(r"\b(AKIA[0-9A-Z]{16})\b"),
            re.compile(r"\bgh[pousr]_[A-Za-z0-9]{30,}\b"),
            re.compile(r"\bsk-[A-Za-z0-9_-]{20,}\b"),
            re.compile(r"\bAIza[0-9A-Za-z_-]{35}\b"),  # Google API keys (Gemini)
            re.compile(r"\bgithub_pat_[A-Za-z0-9_]{20,}\b"),
            re.compile(r"\bxox[baprs]-[A-Za-z0-9-]{10,}\b"),
            re.compile(r"\bATATT[A-Za-z0-9_=.-]{20,}"),  # Atlassian API tokens
            re.compile(r"-----BEGIN [A-Z ]*PRIVATE KEY-----.*?-----END [A-Z ]*PRIVATE KEY-----", re.S),
        ]
    out = text
    out = _SECRET_PATTERNS[0].sub(lambda m: f"{m.group(1)}{m.group(2)}[REDACTED]", out)
    for p in _SECRET_PATTERNS[1:]:
        out = p.sub("[REDACTED]", out)
    return out


_STORED_PATTERNS = [
    re.compile(r"-----BEGIN [A-Z ]*PRIVATE KEY-----.*?-----END [A-Z ]*PRIVATE KEY-----", re.S),
    re.compile(r"\bAKIA[0-9A-Z]{16}\b"),
    re.compile(r"\bgh[pousr]_[A-Za-z0-9]{30,}\b"),
    re.compile(r"\bgithub_pat_[A-Za-z0-9_]{50,}\b"),
    re.compile(r"\bxox[baprs]-[A-Za-z0-9-]{10,}\b"),
    re.compile(r"\bsk-[A-Za-z0-9_-]{20,}\b"),
    re.compile(r"\bAIza[0-9A-Za-z_-]{35}\b"),
    re.compile(r"\beyJ[A-Za-z0-9_-]{8,}\.[A-Za-z0-9_-]{8,}\.[A-Za-z0-9_-]{8,}\b"),
]
_URL_CREDS = re.compile(r"(://[^/\s:@\"']+:)[^@\s/\"']{3,}(@)")
# a quoted literal assigned to a secret-looking name; unquoted values (function calls, variables) are left alone
_QUOTED_SECRET = re.compile(
    r"(?i)\b((?:[\w-]*(?:password|passwd|secret|api[_-]?key|access[_-]?key|auth[_-]?token|private[_-]?key)[\w-]*|token))"
    r"(\s*[:=]\s*)([\"'])[^\"'\s]{12,}\3"
)


def redact_stored(text: str) -> tuple[str, int]:
    """High-confidence secret removal for text we persist and display (chunks, diffs, PR text).

    Deliberately narrower than `redact_secrets`: code like `token = get_token()` must survive so citations and search
    still match the source. Returns (redacted_text, number_of_redactions).
    """
    count = 0

    def sub(pattern: re.Pattern, repl, s: str) -> str:
        nonlocal count
        new, n = pattern.subn(repl, s)
        count += n
        return new

    out = text
    for p in _STORED_PATTERNS:
        out = sub(p, "[REDACTED]", out)
    out = sub(_URL_CREDS, r"\1[REDACTED]\2", out)
    out = sub(_QUOTED_SECRET, lambda m: f"{m.group(1)}{m.group(2)}{m.group(3)}[REDACTED]{m.group(3)}", out)
    return out, count
