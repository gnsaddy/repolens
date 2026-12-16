from functools import lru_cache

from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_prefix="REPOLENS_", env_file=".env", extra="ignore")

    env: str = "dev"
    database_url: str = "sqlite:///./repolens.db"
    # Auth
    jwt_secret: str = "dev-insecure-change-me"
    jwt_ttl_minutes: int = 60 * 12
    investigation_timeout_s: int = 300  # a run that takes longer is stopped and marked failed (0 = no limit)
    # Where the client address comes from. 0 = the direct peer. Behind N trusted proxies that each append to
    # X-Forwarded-For (ingress, web), set N so the address is read from the right place and cannot be spoofed.
    trusted_proxy_hops: int = 0
    rate_limit_enabled: bool = True
    rate_limit_ip_per_minute: int = 600  # every /api call from one address
    rate_limit_user_per_minute: int = 1200  # every call from one signed-in session
    rate_limit_heavy_per_minute: int = 30  # model-backed and indexing calls, per session
    rate_limit_auth_per_minute: int = 20  # sign-in, registration and single-sign-on discovery, per address
    max_body_mb: int = 32  # larger request bodies are refused
    max_upload_mb: int = 100  # document imports (several files, each up to 25 MB) may be larger; nothing else is
    metrics_token: str = ""  # when set, /metrics needs this bearer token
    # How long old records are kept before the daily sweep removes them (0 = keep forever).
    retention_feedback_days: int = 365
    retention_audit_days: int = 730
    retention_sessions_days: int = 30  # ended or expired sign-ins and used or expired invitation links
    retention_investigation_days: int = 0  # reports are kept until deleted, unless set
    retention_drafts_days: int = 180  # feature drafts and persona reviews; 0 keeps them until deleted
    log_level: str = "INFO"
    log_file: str = ""  # also write logs to this file, rotated (empty = standard output only)
    log_max_mb: int = 10  # size of one log file before it is rotated
    log_backups: int = 5  # rotated files kept: at most (backups + 1) x max_mb on disk
    session_idle_minutes: int = 60 * 8  # a session unused this long is ended (0 = never)
    login_max_failures: int = 5  # wrong passwords per account and address before pausing
    login_window_seconds: int = 600
    allow_registration: bool = True
    # Externally visible base URL (https://repolens.example.com), used for the SSO redirect URI.
    public_url: str = ""
    # Secrets at rest (Fernet key, urlsafe base64 32 bytes). Derived from jwt_secret when empty (dev only).
    secret_key: str = ""
    cors_origins: list[str] = Field(default_factory=lambda: ["http://localhost:5173"])
    # Repositories
    repos_dir: str = "./data/repos"
    max_file_bytes: int = 400_000
    # Git clones are blob-less ("blob:none") and have no working tree: history is complete, file contents are fetched
    # in one batch when indexing. Set to "" for a full clone.
    clone_filter: str = "blob:none"
    max_branches: int = 8
    # Checkouts of git repositories unused for this many days are deleted (re-cloned on the next index). 0 disables.
    checkout_ttl_days: int = 30
    # A failed index is tried again after each of these many seconds when the error can pass by itself (a timeout, a
    # network drop); a wrong path or password is not retried. Empty turns retries off.
    index_retry_delays: list[float] = Field(default_factory=lambda: [60.0, 300.0])
    # Seconds to wait before an automatic run is tried again after GitHub could not be reached (one entry per retry).
    # Empty turns it off. A refusal (a token without access) is never retried.
    automation_retry_delays: list[float] = Field(default_factory=lambda: [60.0, 300.0, 900.0])
    # Seconds git may take to read a repository's commit history while indexing. A blob-less clone fetches the files
    # each commit changed as it goes, so a big repository such as OpenSSL needs far longer than the 120 seconds of
    # other git calls.
    git_history_timeout: int = 900
    # Once this many hours, repositories that changed since their last index (and ones whose last index failed) are
    # indexed again. 0 turns it off.
    auto_reindex_hours: float = 24.0
    # How often, in seconds, RepoLens asks GitHub for newly merged pull requests, for the rules that review merges.
    # Never more often than every 30 seconds. 0 turns the check off.
    merge_check_seconds: float = 60.0
    # When an index finishes and the workspace has saved questions, a free retrieval run checks them once this many
    # seconds have passed with nothing else indexing (several repositories finish together: one run, not one each).
    auto_quality_checks: bool = True
    auto_quality_delay_s: float = 120.0
    # Dependencies between repositories are worked out again this many seconds after the last index finishes, so a new
    # one is noticed even when nobody has the Graph page open.
    auto_link_refresh: bool = True
    auto_link_delay_s: float = 60.0
    # Local (server-side path) repositories are only allowed under these roots outside dev
    local_repo_roots: list[str] = Field(default_factory=list)
    # Embeddings: "hash" (local, offline) or "openai" (OpenAI-compatible endpoint)
    embedding_provider: str = "hash"
    embedding_dim: int = 256
    embedding_model: str = "text-embedding-3-small"
    embedding_base_url: str = "https://api.openai.com/v1"
    embedding_api_key: str = ""
    embedding_send_dimensions: bool = True  # some providers (e.g. Voyage) reject the OpenAI `dimensions` field
    # Answer memory: re-worded repeats of a question are answered from what the model already said (no tokens)
    answer_memory_enabled: bool = True
    answer_memory_threshold: float = 0.92  # cosine similarity of the two questions
    answer_memory_word_threshold: float = 0.8  # overlap of the questions' content words
    answer_memory_ttl_hours: int = 72
    answer_memory_max_entries: int = 2000
    # Second-stage reranking of search results: "none" | "lexical" (offline) | "api" (Cohere/Jina/Voyage-style /rerank)
    rerank_provider: str = "lexical"
    rerank_base_url: str = ""
    rerank_model: str = "rerank-v3.5"
    rerank_api_key: str = ""
    rerank_timeout_s: float = 10.0
    rerank_depth: int = 30  # candidates re-scored per query
    # Vector hits below this cosine similarity are ignored (raise to ~0.3 for hosted embedding models)
    vector_min_similarity: float = 0.15
    # LLM: "heuristic" (offline, no external calls), "anthropic", "openai" (OpenAI-compatible)
    llm_provider: str = "heuristic"
    llm_model: str = "claude-sonnet-5-5"
    llm_base_url: str = "https://api.openai.com/v1"
    llm_api_key: str = ""
    # Models on your own hardware. In production an address on this machine or a private network is refused unless it
    # is listed here as host:port, comma separated (for example "host.docker.internal:11434").
    local_model_hosts: str = ""
    local_model_timeout_s: float = 600.0  # a model on a laptop can take minutes; hosted ones get two
    # Knowledge graph
    kg_semantic_threshold: float = 0.30  # min cosine for RELATED_TO edges
    kg_semantic_top_k: int = 3
    # Budgets (USD); 0 disables
    daily_budget_usd: float = 0.0
    monthly_budget_usd: float = 0.0
    # Pricing per 1M tokens, versioned: {"model": {"input": x, "output": y, "cached_input": z}}
    pricing_version: str = "2026-10-01"
    pricing_json: str = ""
    # Investigation limits
    max_investigation_loops: int = 2
    run_jobs_inline: bool = False  # tests: run background jobs synchronously
    background_loops: bool = True  # tests turn this off (the loops share the test connection)
    # Background work is kept in the database (the jobs table). Each API process runs workers that take it; set
    # REPOLENS_JOB_WORKERS=false on a process that should only serve requests (another process then runs the work).
    job_workers: bool = True
    job_poll_seconds: float = 1.0  # how often an idle worker looks for new work (work queued here wakes it at once)
    job_lease_seconds: float = 300.0  # a job whose worker stops renewing it for this long is taken by another worker
    # Telemetry
    otlp_endpoint: str = ""
    service_name: str = "repolens-api"
    # GitHub App (optional)
    github_webhook_secret: str = ""
    # OAuth App client id used for the "Connect with GitHub" device flow (public value; no secret needed)
    github_client_id: str = ""
    # OAuth App for "Sign in with GitHub" (web flow; the secret stays on the server). Register it on GitHub with the
    # callback URL shown in Settings; each workspace then chooses which e-mail domains may sign in.
    github_login_client_id: str = ""
    github_login_client_secret: str = ""


@lru_cache
def get_settings() -> Settings:
    return Settings()
