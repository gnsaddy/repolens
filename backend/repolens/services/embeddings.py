"""Embedding providers. `hash` is a local, deterministic, offline identifier-aware embedder."""

import hashlib
import math
import re
import time
from functools import lru_cache

import httpx
from sqlalchemy.orm import Session

from ..config import get_settings
from .local_models import is_local_url, validate_model_url
from .search_models import EmbedConfig, SearchModelError, effective, host_of

HOSTED_TIMEOUT_S = 60.0
# Set only by the repository comparison, which indexes the same files again for every case: text -> vector
RUN_CACHE: dict[tuple, list[float]] | None = None

_TOKEN_RE = re.compile(r"[A-Za-z_][A-Za-z0-9_]*|\d+")
_CAMEL_RE = re.compile(r"[A-Z]+(?=[A-Z][a-z])|[A-Z]?[a-z]+|[A-Z]+|\d+")


def stem(word: str) -> str:
    """Very light suffix stripping so 'reserving', 'reserved' and 'reserve' meet. Added as an extra token."""
    w = word
    if len(w) > 5 and w.endswith("ing"):
        w = w[:-3]
    elif len(w) > 4 and w.endswith("ed"):
        w = w[:-2]
    elif len(w) > 4 and w.endswith("es"):
        w = w[:-2]
    elif len(w) > 3 and w.endswith("s") and not w.endswith("ss"):
        w = w[:-1]
    if len(w) > 4 and w.endswith("e"):
        w = w[:-1]
    return w


def tokenize(text: str) -> list[str]:
    """Identifier-aware tokens: splits snake_case and camelCase, keeps the original identifier too."""
    out: list[str] = []
    for raw in _TOKEN_RE.findall(text):
        low = raw.lower()
        out.append(low)
        if len(low) >= 5 and low.isalpha() and (st := stem(low)) != low:
            out.append(st)
        parts = [p.lower() for piece in raw.split("_") for p in _CAMEL_RE.findall(piece)]
        if len(parts) > 1:
            out.extend(parts)
    return out


@lru_cache(maxsize=262_144)
def _slot(feature: str, dim: int) -> tuple[int, float]:
    """Which of the `dim` positions a feature lands on, and with which sign. Cached: words and word pairs repeat."""
    h = int.from_bytes(hashlib.blake2b(feature.encode(), digest_size=8).digest(), "big")
    return h % dim, 1.0 if (h >> 63) & 1 else -1.0


def hash_embed(text: str, dim: int) -> list[float]:
    """The same vector as always (recipe `local-hash-v1`), computed about twice as fast."""
    vec = [0.0] * dim
    toks = tokenize(text)
    for i, t in enumerate(toks):
        k, sign = _slot(t, dim)
        vec[k] += sign
        if i + 1 < len(toks):
            k, sign = _slot(t + " " + toks[i + 1], dim)
            vec[k] += 0.5 * sign
    norm = math.sqrt(sum(v * v for v in vec)) or 1.0
    return [v / norm for v in vec]


def cosine(a: list[float], b: list[float]) -> float:
    return sum(x * y for x, y in zip(a, b, strict=False))


class Embedder:
    """Makes vectors with the model in use. Pass the caller's session so a model chosen in the app is honoured; with
    no session and no `config` it is the server's own setting (evaluations and tests)."""

    def __init__(self, db: Session | None = None, config: EmbedConfig | None = None):
        self.config = config or effective(db)
        self.provider, self.model, self.dim = self.config.provider, self.config.model, self.config.dim
        self.last_usage: dict = {}
        if self.config.source == "settings":  # the production allow list still holds after the choice was made
            try:
                validate_model_url(self.config.base_url)
            except Exception as e:
                raise SearchModelError(str(e)) from None

    def embed(self, texts: list[str]) -> list[list[float]]:
        if not texts:
            return []
        started = time.time()
        if self.provider == "hash":
            vecs = [hash_embed(t, self.dim) for t in texts]
            self.last_usage = {
                "input_tokens": sum(len(tokenize(t)) for t in texts),
                "latency_ms": int((time.time() - started) * 1000),
                "usage_source": "local",
            }
            return vecs
        wanted = [t[:8000] for t in texts]
        keys = [(self.config.fingerprint, t) for t in wanted]
        cache = RUN_CACHE
        todo = [i for i, k in enumerate(keys) if cache is None or k not in cache]
        got: dict[int, list[float]] = {}
        tokens = 0
        for start in range(0, len(todo), 64):
            batch = todo[start : start + 64]
            vectors, used = self._call([wanted[i] for i in batch])
            tokens += used
            for i, v in zip(batch, vectors, strict=True):
                got[i] = v
                if cache is not None:
                    cache[keys[i]] = v
        self.last_usage = {
            "input_tokens": tokens,
            "latency_ms": int((time.time() - started) * 1000),
            "usage_source": "provider_reported",
        }
        return [got[i] if i in got else (cache or {})[keys[i]] for i in range(len(wanted))]

    def _call(self, batch: list[str]) -> tuple[list[list[float]], int]:
        cfg = self.config
        host = host_of(cfg.base_url)
        timeout = get_settings().local_model_timeout_s if is_local_url(cfg.base_url) else HOSTED_TIMEOUT_S
        try:
            r = httpx.post(
                f"{cfg.base_url.rstrip('/')}/embeddings",
                headers={"Authorization": f"Bearer {cfg.api_key}"} if cfg.api_key else {},  # local servers need none
                json={
                    "model": cfg.model,
                    "input": batch,
                    **({"dimensions": cfg.dim} if cfg.send_dimensions else {}),
                },
                timeout=timeout,
            )
            r.raise_for_status()
            data = r.json()
            vectors = [d["embedding"] for d in data["data"]]
            used = (data.get("usage") or {}).get("prompt_tokens", 0)
        except httpx.HTTPStatusError as e:
            raise SearchModelError(
                f"The search model server at {host} answered {e.response.status_code} for '{cfg.model}'. Check that "
                "the model is installed there and makes embeddings."
            ) from None
        except httpx.TimeoutException:
            raise SearchModelError(
                f"The search model server at {host} timed out after {int(timeout)} seconds."
            ) from None
        except httpx.HTTPError:
            raise SearchModelError(
                f"Could not connect to the search model server at {host}. Check that it is running."
            ) from None
        except (ValueError, KeyError, TypeError):
            raise SearchModelError(f"{host} did not answer like an embeddings service. Check the address.") from None
        if len(vectors) != len(batch):
            raise SearchModelError(f"{host} returned {len(vectors)} vectors for {len(batch)} texts.")
        if cfg.source == "settings" and cfg.dim and any(len(v) != cfg.dim for v in vectors):
            raise SearchModelError(
                f"'{cfg.model}' now makes vectors of another size than when it was chosen. Choose it again in Settings."
            )
        return vectors, used
