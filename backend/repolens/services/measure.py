"""Run the real-bug evaluation on one of the organisation's own repositories, in a separate process.

The evaluation builds throwaway databases and clones, so it never shares a process or database with the server. Nothing
is downloaded and no language model is called. Each run is stored so the numbers can be compared later."""

import json
import logging
import os
import subprocess
import sys
import threading
from datetime import UTC, datetime, timedelta
from pathlib import Path

from sqlalchemy import select
from sqlalchemy.orm import Session

from ..db import session_factory
from ..evals.metrics import mrr, recall_at_k
from ..models import EvalRun, Repository
from .search_models import EmbedConfig, effective

log = logging.getLogger("repolens.measure")

MAX_CASES = 15
TIMEOUT_S = 20 * 60
STALE = timedelta(minutes=30)
COMPARE_TIMEOUT_S = 60 * 60  # for each of the two models: a model on a laptop embeds a repository slowly
COMPARE_STALE = timedelta(seconds=2 * COMPARE_TIMEOUT_S + 15 * 60)
KEY_ENV = "REPOLENS_COMPARE_EMBED_KEY"  # how a server key reaches the evaluation process: never as an argument

_threads: dict[str, threading.Thread] = {}


def checkout_path(repo: Repository) -> str | None:
    """Where this repository's history lives on disk, if it has been fetched."""
    if repo.source == "local":
        return str(Path(repo.url).expanduser().resolve())
    return repo.local_path if repo.source == "git" and repo.local_path and Path(repo.local_path).is_dir() else None


def running(db: Session, org_id: str) -> EvalRun | None:
    for r in db.scalars(select(EvalRun).where(EvalRun.org_id == org_id, EvalRun.status == "running")):
        started = r.started_at if r.started_at.tzinfo else r.started_at.replace(tzinfo=UTC)
        if started < datetime.now(UTC) - (COMPARE_STALE if r.kind == "compare" else STALE):  # restarted mid-run
            r.status, r.error, r.finished_at = "failed", "The run was interrupted", datetime.now(UTC)
            continue
        return r
    db.commit()
    return None


def summarise(res: dict) -> dict:
    """What a person needs from the raw numbers, with the caveats that go with them."""
    n = res.get("cases", 0)
    out = {
        "cases": n,
        "random_top3": res.get("random_top3", 0),
        "retrieval": {k: res.get(f"retrieval_{k}") for k in ("top1", "top3", "top5", "mrr")},
        "investigation": {k: res.get(f"investigation_{k}") for k in ("top1", "top3", "top5", "mrr")},
        "top3_ci95": res.get("investigation_top3_ci95") or res.get("retrieval_top3_ci95"),
        "rows": res.get("rows", [])[:MAX_CASES],
    }
    out["caveats"] = [
        "Each question is the author's own commit message for a bug fix, which is tidier than a real ticket.",
        "File names in the message are hidden. The index is rebuilt as it was just before the fix.",
        f"{n} case(s) is a small sample: read the range, not just the headline.",
        "No language model is used, so this measures finding the right files, not how well an answer reads.",
    ]
    return out


def _execute(run_id: str, path: str, cases: int) -> None:
    db = session_factory()()
    try:
        run = db.get(EvalRun, run_id)
        assert run is not None
        try:
            proc = subprocess.run(
                [sys.executable, "-I", "-m", "repolens.evals.suites", "--suite", "bugs", "--repo", path]
                + ["--cases", str(cases)],
                capture_output=True,
                text=True,
                timeout=TIMEOUT_S,
                check=False,
            )
            if proc.returncode != 0:
                raise RuntimeError((proc.stderr.strip().splitlines() or ["the evaluation failed"])[-1][:300])
            data = json.loads(proc.stdout[proc.stdout.index("{") :])["bugs"]
            if not data.get("cases"):
                raise RuntimeError(
                    "No usable bug fixes were found in this repository's history (commits that say fix/resolve and "
                    "change 1–4 source files). Try a repository with more history."
                )
            run.result, run.status = summarise(data), "completed"
        except subprocess.TimeoutExpired:
            run.status, run.error = "failed", "Took longer than 20 minutes. Try fewer cases or a smaller repository."
        except Exception as e:
            log.exception("evaluation failed for %s", run.repo_id)
            run.status, run.error = "failed", str(e)[:400]
        run.finished_at = datetime.now(UTC)
        db.commit()
    finally:
        db.close()


# ------------------------------------------------------------------------------------- comparing two search models
def _embed_args(cfg: EmbedConfig) -> tuple[list[str], dict[str, str]]:
    if cfg.provider == "hash":
        return ["--embedder", "hash", "--embed-dim", str(cfg.dim)], {}
    args = ["--embedder", "http", "--embed-base-url", cfg.base_url, "--embed-model", cfg.model]
    args += ["--embed-dim", str(cfg.dim)]
    if not cfg.send_dimensions:
        args.append("--embed-no-dimensions")
    if not cfg.api_key:
        return args, {}
    return [*args, "--embed-key-env", KEY_ENV], {KEY_ENV: cfg.api_key}


def _search_run(path: str, cases: int, cfg: EmbedConfig) -> dict:
    """One model over the repository's bug fixes, search only, in a process of its own with a throwaway database."""
    args, extra = _embed_args(cfg)
    proc = subprocess.run(
        [sys.executable, "-I", "-m", "repolens.evals.suites", "--suite", "bugs", "--repo", path]
        + ["--cases", str(cases), "--no-investigate", *args],
        capture_output=True,
        text=True,
        timeout=COMPARE_TIMEOUT_S,
        check=False,
        env={**os.environ, **extra},
    )
    if proc.returncode != 0:
        reason = (proc.stderr.strip().splitlines() or ["the evaluation failed"])[-1][:300]
        raise RuntimeError(f"{cfg.model}: {reason.replace(cfg.api_key, '[key]') if cfg.api_key else reason}")
    data = json.loads(proc.stdout[proc.stdout.index("{") :])["bugs"]
    if not data.get("cases"):
        if data.get("not_indexed"):
            raise RuntimeError(f"{cfg.model}: the repository could not be indexed. {data.get('not_indexed_why', '')}")
        raise RuntimeError(
            "No usable bug fixes were found in this repository's history (commits that say fix/resolve and "
            "change 1–4 source files). Try a repository with more history."
        )
    return data


def summarise_compare(current: dict, candidate: dict, names: tuple[str, str]) -> dict:
    """Both models on the bug fixes that both could be tested on, and where one ranked the right file better."""
    theirs = {r["commit"]: r for r in candidate.get("rows", [])}
    rows = [
        {
            "commit": r["commit"],
            "report": r["report"],
            "current_rank": r["retrieval_rank"],
            "candidate_rank": theirs[r["commit"]]["retrieval_rank"],
        }
        for r in current.get("rows", [])
        if r["commit"] in theirs
    ]
    n = len(rows)
    if not n:
        raise RuntimeError("No bug fix could be tested with both models")

    def side(name: str, key: str, data: dict) -> dict:
        ranks = [r[key] for r in rows]
        return {
            "model": name,
            "top1": round(recall_at_k(ranks, 1), 3),
            "top3": round(recall_at_k(ranks, 3), 3),
            "top5": round(recall_at_k(ranks, 5), 3),
            "mrr": round(mrr(ranks), 3),
            "seconds": data.get("seconds", 0),
        }

    def place(rank: int | None) -> float:
        return float("inf") if rank is None else rank

    better = sum(place(r["candidate_rank"]) < place(r["current_rank"]) for r in rows)
    worse = sum(place(r["candidate_rank"]) > place(r["current_rank"]) for r in rows)
    if better == worse:
        verdict = f"No clear difference: {names[1]} did better on {better} of {n} bug fixes and worse on {worse}."
    else:
        verdict = f"{names[1]} did better on {better} of {n} bug fixes and worse on {worse}."
    caveats = [
        f"{n} bug fix(es) is a small sample: a difference of one or two can be chance.",
        "Each question is the author's own commit message for a bug fix, which is tidier than a real ticket.",
        "This measures search only (which files come up), not the answers a language model writes.",
        "Both used the same similarity threshold (REPOLENS_VECTOR_MIN_SIMILARITY); another may suit a model better.",
        "Times cover indexing and searching every case, asking the model for each text once. They depend on what else "
        "the computer was doing.",
    ]
    dropped = max(current.get("cases", n), candidate.get("cases", n)) - n
    skipped = current.get("not_indexed", 0) + candidate.get("not_indexed", 0)
    if dropped or skipped:
        why = current.get("not_indexed_why") or candidate.get("not_indexed_why") or ""
        caveats.insert(0, f"Some bug fixes could not be tested with both models and are left out. {why}".strip())
    return {
        "cases": n,
        "current": side(names[0], "current_rank", current),
        "candidate": side(names[1], "candidate_rank", candidate),
        "better": better,
        "worse": worse,
        "same": n - better - worse,
        "verdict": verdict,
        "rows": rows,
        "caveats": caveats,
    }


def _execute_compare(run_id: str, path: str, cases: int, current: EmbedConfig, candidate: EmbedConfig) -> None:
    db = session_factory()()
    try:
        run = db.get(EvalRun, run_id)
        assert run is not None
        try:
            now = _search_run(path, cases, current)
            new = _search_run(path, cases, candidate)
            run.result, run.status = summarise_compare(now, new, (current.model, candidate.model)), "completed"
        except subprocess.TimeoutExpired:
            run.status, run.error = "failed", "One model took longer than an hour. Try fewer cases."
        except Exception as e:
            log.exception("comparison failed for %s", run.repo_id)
            run.status, run.error = "failed", str(e)[:400]
        run.finished_at = datetime.now(UTC)
        db.commit()
    finally:
        db.close()


def start_compare(
    db: Session, org_id: str, user_id: str, repo: Repository, cases: int, choice: dict, inline: bool
) -> EvalRun:
    """Compare the model in use with `choice` (a probed {base_url, model, dim}). The live index is not touched."""
    path = checkout_path(repo)
    if path is None:
        raise ValueError("Index this repository first so its history is available")
    current = effective(db)
    candidate = EmbedConfig("openai", choice["model"], choice["base_url"], choice["dim"], "", False, "server")
    run = EvalRun(org_id=org_id, repo_id=repo.id, user_id=user_id, cases=max(3, min(cases, MAX_CASES)), kind="compare")
    db.add(run)
    db.commit()
    args = (run.id, path, run.cases, current, candidate)
    if inline:
        _execute_compare(*args)
        db.refresh(run)
    else:
        _threads[run.id] = threading.Thread(target=_execute_compare, args=args, name="compare", daemon=True)
        _threads[run.id].start()
    return run


def start(db: Session, org_id: str, user_id: str, repo: Repository, cases: int, inline: bool) -> EvalRun:
    path = checkout_path(repo)
    if path is None:
        raise ValueError("Index this repository first so its history is available")
    run = EvalRun(org_id=org_id, repo_id=repo.id, user_id=user_id, cases=max(3, min(cases, MAX_CASES)))
    db.add(run)
    db.commit()
    if inline:
        _execute(run.id, path, run.cases)
        db.refresh(run)
    else:
        t = threading.Thread(target=_execute, args=(run.id, path, run.cases), name="measure", daemon=True)
        _threads[run.id] = t
        t.start()
    return run
