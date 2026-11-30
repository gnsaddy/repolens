"""The model behind search by meaning (embeddings): which one is in use, and changing it safely.

The server's REPOLENS_EMBEDDING_* settings are the default. An admin may choose a model on a local server instead; the
choice is stored once for the whole server, because every workspace shares the same vector columns. Changing it
computes every new vector from the text already stored (nothing is cloned or read again) while the old model keeps
serving, then swaps everything in one transaction. If anything fails first, nothing has changed."""

import logging
import threading
from array import array
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from urllib.parse import urlparse

from sqlalchemy import delete, func, inspect, select, text, update
from sqlalchemy.exc import DBAPIError
from sqlalchemy.orm import Session

from ..config import get_settings
from ..db import session_factory
from ..models import AnswerMemory, Change, CodeChunk, MemoryEntry, Organization, Repository, SearchModel
from .local_models import is_local_url, validate_model_url

log = logging.getLogger("repolens.search_models")

KEY = "server"
MAX_DIM = 2000  # the most a pgvector HNSW index takes
BATCH = 64
LOCK_TIMEOUT_S = 60  # the longest the swap waits for open work; searches queue behind it meanwhile
STALE_JOB = timedelta(minutes=15)  # no progress for this long and no thread here: the server restarted
VECTOR_TABLES = ("code_chunks", "changes", "memory_entries", "answer_memory")

_threads: dict[str, threading.Thread] = {}


class SearchModelError(RuntimeError):
    """The search model could not be used; the message says why, for the person."""


@dataclass(frozen=True)
class EmbedConfig:
    provider: str  # hash | openai
    model: str
    base_url: str
    dim: int
    api_key: str
    send_dimensions: bool
    source: str  # "server" (environment) | "settings" (chosen in the app)

    @property
    def fingerprint(self) -> tuple[str, str, str, int]:
        return (self.provider, self.model, self.base_url, self.dim)


def env_config() -> EmbedConfig:
    s = get_settings()
    if s.embedding_provider == "hash":
        return EmbedConfig("hash", "local-hash-v1", "", s.embedding_dim, "", False, "server")
    return EmbedConfig(
        s.embedding_provider,
        s.embedding_model,
        s.embedding_base_url,
        s.embedding_dim,
        s.embedding_api_key,
        s.embedding_send_dimensions,
        "server",
    )


def _from_choice(choice: dict) -> EmbedConfig:
    return EmbedConfig("openai", choice["model"], choice["base_url"], int(choice["dim"]), "", False, "settings")


def effective(db: Session | None) -> EmbedConfig:
    """What makes vectors now. It reads through the caller's own session (a second one could disturb the caller's
    transaction). A failed query is raised, never answered with the server default: that would mix vectors. Only a
    database that does not have the table yet (before its migration) gets the default."""
    if db is None:
        return env_config()
    try:
        with db.no_autoflush:
            choice = db.execute(select(SearchModel.active).where(SearchModel.id == KEY)).scalar_one_or_none()
    except DBAPIError:
        db.rollback()
        if inspect(db.get_bind()).has_table(SearchModel.__tablename__):
            raise
        return env_config()
    return _from_choice(choice) if choice else env_config()


# ------------------------------------------------------------------------------------------------ choosing a model
def check_url(url: str) -> str:
    """Only a local server may be chosen in the app, because every piece of indexed code is sent to it."""
    url = url.strip().rstrip("/")
    if not is_local_url(url):
        raise SearchModelError(
            "Only a model server on this machine or your own network can be chosen here, because every piece of "
            "indexed code is sent to it. A hosted service is a server setting (REPOLENS_EMBEDDING_*)."
        )
    try:
        return validate_model_url(url)
    except Exception as e:  # JiraError carries the sentence for the person
        raise SearchModelError(str(e)) from None


def probe(base_url: str, model: str) -> dict:
    """Try a model: the size of its vectors and how long two short texts took."""
    from .embeddings import Embedder

    cfg = EmbedConfig("openai", model, check_url(base_url), 0, "", False, "settings")
    embedder = Embedder(None, config=cfg)
    vectors = embedder.embed(["def add(a, b): return a + b", "How do I add two numbers?"])
    dim = len(vectors[0])
    if not dim or len(vectors[1]) != dim or not any(vectors[0]):
        raise SearchModelError(f"{model} did not return usable vectors. Is it an embedding model?")
    if dim > MAX_DIM:
        raise SearchModelError(
            f"{model} makes vectors of {dim:,} numbers; the search index takes at most {MAX_DIM:,}. Choose another."
        )
    return {"model": model, "base_url": cfg.base_url, "dim": dim, "ms": embedder.last_usage.get("latency_ms", 0)}


def why_not_switch(db: Session) -> str:
    if (db.scalar(select(func.count()).select_from(Organization)) or 0) > 1:
        return (
            "This server has more than one workspace and they share one search index, so it cannot be changed from "
            "one of them. The person who runs the server sets REPOLENS_EMBEDDING_* and runs "
            "python -m repolens.devtools.reembed."
        )
    return ""


def _row(db: Session) -> SearchModel:
    row = db.get(SearchModel, KEY, populate_existing=True)
    if row is None:
        row = SearchModel(id=KEY, active={}, job={})
        db.add(row)
        db.flush()
    return row


def _now() -> str:
    return datetime.now(UTC).isoformat()


def job_status(db: Session) -> dict:
    """The latest switch, with one that stopped being worked on reported as interrupted."""
    row = db.get(SearchModel, KEY, populate_existing=True)
    job = dict(row.job or {}) if row else {}
    if job.get("status") == "running":
        thread = _threads.get(KEY)
        beat = datetime.fromisoformat(job["beat"])
        if not (thread and thread.is_alive()) and datetime.now(UTC) - beat > STALE_JOB:
            job |= {"status": "failed", "error": "The change was interrupted. Nothing was changed."}
    return job


def _save_job(db: Session, **changes) -> None:
    row = _row(db)
    row.job = {**(row.job or {}), **changes, "beat": _now()}
    db.commit()


# ------------------------------------------------------------------------------------------------ computing vectors
def _chunk_text(r) -> str:
    from .indexer import embed_text

    return r.content[:6000] if r.chunk_type == "pr" else embed_text(r)


# what each table's vector is made from: the same text as when the row was first written
SOURCES = (
    (CodeChunk, ("file_path", "parent_symbol", "symbol_name", "content", "chunk_type"), _chunk_text),
    (Change, ("message", "files"), lambda r: f"{r.message}\n" + " ".join(f["path"] for f in r.files)),
    (MemoryEntry, ("summary",), lambda r: r.summary),
)
Staged = dict[tuple[str, str], array]


def _ids(db: Session, model, repo_id: str | None = None) -> list[str]:
    stmt = select(model.id)
    if repo_id:
        stmt = stmt.where(model.repo_id == repo_id)
    return list(db.scalars(stmt))


def _compute(db: Session, embedder, staged: Staged, progress=None, repo_id: str | None = None) -> None:
    """Add a vector to `staged` for every row that has none there yet."""
    todo = []
    for model, columns, make in SOURCES:
        if repo_id and not hasattr(model, "repo_id"):
            continue
        missing = [i for i in _ids(db, model, repo_id) if (model.__tablename__, i) not in staged]
        todo.append((model, columns, make, missing))
    total = len(staged) + sum(len(t[3]) for t in todo)
    for model, columns, make, missing in todo:
        for start in range(0, len(missing), BATCH):
            wanted = missing[start : start + BATCH]
            rows = db.execute(select(model.id, *(getattr(model, c) for c in columns)).where(model.id.in_(wanted))).all()
            if not rows:
                continue
            for r, v in zip(rows, embedder.embed([make(r) for r in rows]), strict=True):
                staged[(model.__tablename__, r.id)] = array("f", v)
            if progress:
                progress(len(staged), total)


def _write(db: Session, staged: Staged) -> None:
    for model, _columns, _make in SOURCES:
        present = set(_ids(db, model))  # a row deleted while the vectors were computed is simply skipped
        rows = [
            {"id": i, "embedding": list(v)}
            for (table, i), v in staged.items()
            if table == model.__tablename__ and i in present
        ]
        for start in range(0, len(rows), 500):
            db.execute(update(model), rows[start : start + 500])


def _column_type(db: Session) -> str:
    return db.execute(
        text(
            "SELECT format_type(atttypid, atttypmod) FROM pg_attribute "
            "WHERE attrelid = 'code_chunks'::regclass AND attname = 'embedding'"
        )
    ).scalar_one()


def _swap(db: Session, cfg: EmbedConfig, choice: dict, staged: Staged, embedder) -> None:
    """Everything in one transaction: new vectors, a new column size if needed, and the new choice."""
    db.commit()
    postgres = db.get_bind().dialect.name == "postgresql"
    if postgres:  # searches go on reading; writes wait until the swap is done
        db.execute(text(f"SET LOCAL lock_timeout = '{int(LOCK_TIMEOUT_S)}s'"))
        db.execute(text(f"LOCK TABLE {', '.join(VECTOR_TABLES)} IN EXCLUSIVE MODE"))
    _compute(db, embedder, staged)  # rows added while the others were computed
    db.execute(delete(AnswerMemory))  # remembered answers are matched by their old vectors
    resize = postgres and _column_type(db) != f"vector({int(cfg.dim)})"
    if resize:
        db.execute(text("DROP INDEX IF EXISTS ix_code_chunks_vec"))
        for table in VECTOR_TABLES:
            db.execute(text(f"ALTER TABLE {table} ALTER COLUMN embedding TYPE vector({int(cfg.dim)}) USING NULL"))
    _write(db, staged)
    if resize and cfg.dim <= MAX_DIM:
        db.execute(text("CREATE INDEX ix_code_chunks_vec ON code_chunks USING hnsw (embedding vector_cosine_ops)"))
    _row(db).active = choice
    db.commit()


def _refresh_derived(db: Session) -> list[str]:
    """What was worked out from the vectors: the graph's "related to" links, and the note of what made them."""
    from . import embedding_state
    from .graph import build_repo_graph

    problems = []
    for repo_id in list(db.scalars(select(Repository.id).where(Repository.indexed_sha.is_not(None)))):
        try:
            repo = db.get(Repository, repo_id, populate_existing=True)
            if repo is not None:
                build_repo_graph(db, repo)
                db.commit()
        except Exception:  # noqa: BLE001 - the vectors are already right; a graph is rebuilt by the next index
            log.exception("could not rebuild the graph of %s", repo_id)
            db.rollback()
            problems.append(repo_id)
    for org_id in list(db.scalars(select(Organization.id))):
        embedding_state.record(db, org_id)
    return problems


def rebuild(db: Session, choice: dict | None, progress=None) -> dict:
    """Make every stored vector with `choice` (None: the server default) and switch to it. Raises, having changed
    nothing, if a vector cannot be made."""
    from .embeddings import Embedder

    cfg = _from_choice(choice) if choice else env_config()
    embedder = Embedder(None, config=cfg)
    staged: Staged = {}
    _compute(db, embedder, staged, progress)
    try:
        _swap(db, cfg, choice or {}, staged, embedder)
    except Exception:
        db.rollback()
        raise
    try:  # from here on the change is saved: a failure is a warning, never "nothing was changed"
        problems = _refresh_derived(db)
        warning = f"The graph of {len(problems)} repositories could not be rebuilt; index again." if problems else ""
    except Exception:  # noqa: BLE001
        log.exception("the search model changed, but what depends on it could not all be refreshed")
        db.rollback()
        warning = "The model was changed, but the graph or the status could not be refreshed. Index again."
    return {"vectors": len(staged), "model": cfg.model, "dim": cfg.dim, "warning": warning}


def reembed_repo(db: Session, repo_id: str) -> None:
    """For an index run during which the model changed: make that repository's vectors again with the current one."""
    from .embeddings import Embedder

    staged: Staged = {}
    _compute(db, Embedder(db), staged, repo_id=repo_id)
    _write(db, staged)


# ------------------------------------------------------------------------------------------------ the background job
def _execute(choice: dict | None) -> None:
    db = session_factory()()
    try:
        try:
            result = rebuild(db, choice, lambda done, total: _save_job(db, done=done, total=total))
            _save_job(db, status="done", done=result["vectors"], total=result["vectors"], warning=result["warning"])
        except Exception as e:  # noqa: BLE001 - reported to the person who asked
            log.exception("changing the search model failed")
            db.rollback()
            reason = str(e).splitlines()[0][:300] if str(e) else type(e).__name__
            _save_job(db, status="failed", error=f"{reason} Nothing was changed.")
    finally:
        db.close()


def start_switch(db: Session, user_id: str, choice: dict | None, inline: bool) -> dict:
    """Start changing to `choice` (a probed {base_url, model, dim}), or back to the server default (None)."""
    reason = why_not_switch(db)
    if not reason and job_status(db).get("status") == "running":
        reason = "The search model is already being changed. Wait for it to finish."
    if not reason and db.scalar(select(Repository.id).where(Repository.status == "indexing").limit(1)):
        reason = "A repository is being indexed. Wait for it to finish, then try again."
    if reason:
        raise ValueError(reason)
    stored = {k: choice[k] for k in ("base_url", "model", "dim")} if choice else None
    row = _row(db)
    row.job = {
        "status": "running",
        "target": stored["model"] if stored else env_config().model,
        "done": 0,
        "total": 0,
        "error": "",
        "warning": "",
        "by": user_id,
        "started_at": _now(),
        "beat": _now(),
    }
    db.commit()
    if inline:
        _execute(stored)
    else:
        _threads[KEY] = threading.Thread(target=_execute, args=(stored,), name="search-model", daemon=True)
        _threads[KEY].start()
    return job_status(db)


def view(db: Session) -> dict:
    now, default = effective(db), env_config()
    return {
        "current": {
            "provider": now.provider,
            "model": now.model,
            "dim": now.dim,
            "source": now.source,
            "base_url": now.base_url if now.source == "settings" else "",
        },
        "default": {"model": default.model, "dim": default.dim},
        "why_not": why_not_switch(db),
        "job": job_status(db) or None,
    }


def host_of(url: str) -> str:
    return urlparse(url).netloc
