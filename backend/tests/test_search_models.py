"""Changing the model behind search by meaning: every stored vector must come from the new one, or nothing changes."""

from datetime import UTC, datetime, timedelta
from pathlib import Path

import httpx
import pytest

from repolens import config, db
from repolens.models import AnswerMemory, Change, CodeChunk, MemoryEntry, Repository, SearchModel
from tests.conftest import register
from tests.test_api import add_repo

URL = "http://localhost:11434/v1"
VECTOR_TABLES = ("code_chunks", "changes", "memory_entries", "answer_memory")


@pytest.fixture(autouse=True)
def vector_columns(session):
    """On PostgreSQL a change of model resizes columns of the shared test database: put them back for the next test."""
    yield
    if db.get_engine().dialect.name != "postgresql":
        return
    session.rollback()
    with db.get_engine().begin() as conn:
        conn.exec_driver_sql("SET LOCAL lock_timeout = '20s'")
        conn.exec_driver_sql(f"TRUNCATE {', '.join(VECTOR_TABLES)}, search_model CASCADE")
        conn.exec_driver_sql("DROP INDEX IF EXISTS ix_code_chunks_vec")
        for table in VECTOR_TABLES:
            conn.exec_driver_sql(f"ALTER TABLE {table} ALTER COLUMN embedding TYPE vector(256) USING NULL")
        conn.exec_driver_sql("CREATE INDEX ix_code_chunks_vec ON code_chunks USING hnsw (embedding vector_cosine_ops)")


@pytest.fixture
def embed_server(monkeypatch):
    """A fake local embedding server. `dims` is the vector size of each model it has."""
    state = type("S", (), {"dims": {"tiny-embed": 8, "mini-embed": 12}, "calls": [], "fail": None})()

    def post(url, headers=None, json=None, timeout=None):
        state.calls.append({"url": url, "headers": headers or {}, "json": json})
        if state.fail:
            raise state.fail
        dim = state.dims.get(json["model"])
        request = httpx.Request("POST", url)
        if dim is None:
            return httpx.Response(404, json={"error": {"message": "model not found"}}, request=request)
        data = [{"embedding": [(len(t) % (i + 7)) + 1.0 for i in range(dim)]} for t in json["input"]]
        return httpx.Response(200, json={"data": data, "usage": {}}, request=request)

    monkeypatch.setattr(httpx, "post", post)
    return state


@pytest.fixture
def listing(monkeypatch):
    from repolens.services import llm

    def handle(r: httpx.Request) -> httpx.Response:
        return httpx.Response(200, json={"data": [{"id": "gemma3:4b"}, {"id": "tiny-embed"}]})

    monkeypatch.setattr(llm, "_models_transport", httpx.MockTransport(handle))


@pytest.fixture
def indexed(client, auth, demo_repo, session):
    """One indexed repository with commits, a remembered incident and a remembered answer."""
    repo = add_repo(client, auth, demo_repo[0])
    org = session.get(Repository, repo["id"]).org_id
    session.add(MemoryEntry(org_id=org, kind="incident", title="t", summary="profile crashed", embedding=[0.1] * 256))
    session.add(AnswerMemory(org_id=org, kind="knowledge", query="q", scope_key="k", embedding=[0.1] * 256))
    session.commit()
    return repo


def lengths(session, model) -> set[int]:
    session.expire_all()
    got = {len(r.embedding) if r.embedding is not None else 0 for r in session.query(model)}
    session.commit()  # an open read would make PostgreSQL wait before it can resize the column
    return got


def vectors(session):
    return [lengths(session, m) for m in (CodeChunk, Change, MemoryEntry)]


def switch(client, auth, model="tiny-embed", url=URL):
    return client.post("/api/settings/search-model/switch", headers=auth, json={"base_url": url, "model": model})


def state(client, auth):
    return client.get("/api/settings/search-model", headers=auth).json()


def test_the_reembed_tool_leaves_every_stored_vector_made_by_the_new_model(
    client, auth, demo_repo, session, embed_server, monkeypatch
):
    from repolens.devtools import reembed

    repo = add_repo(client, auth, demo_repo[0])
    assert lengths(session, CodeChunk) == {256}
    monkeypatch.setenv("REPOLENS_EMBEDDING_PROVIDER", "openai")
    monkeypatch.setenv("REPOLENS_EMBEDDING_BASE_URL", URL)
    monkeypatch.setenv("REPOLENS_EMBEDDING_MODEL", "tiny-embed")
    monkeypatch.setenv("REPOLENS_EMBEDDING_DIM", "8")
    config.get_settings.cache_clear()
    monkeypatch.setattr(db, "init_engine", lambda url=None: db.get_engine())  # keep the test database
    session.commit()
    reembed.run()
    assert lengths(session, CodeChunk) == {8} and lengths(session, Change) == {8}
    assert client.post(f"/api/repositories/{repo['id']}/index", headers=auth).status_code in (200, 202)
    assert lengths(session, CodeChunk) == {8} and lengths(session, Change) == {8}


def test_a_local_model_is_listed_with_embedding_models_first_then_tested(client, auth, embed_server, listing):
    listed = client.post("/api/settings/search-model/list", headers=auth, json={"base_url": URL}).json()
    assert listed == {"ok": True, "models": ["tiny-embed", "gemma3:4b"]}
    body = {"base_url": URL + "/", "model": "tiny-embed"}
    tested = client.post("/api/settings/search-model/test", headers=auth, json=body).json()
    assert tested["ok"] is True and tested["dim"] == 8 and tested["base_url"] == URL
    assert embed_server.calls[-1]["headers"] == {} and "dimensions" not in embed_server.calls[-1]["json"]
    body = {"base_url": URL, "model": "nope"}
    missing = client.post("/api/settings/search-model/test", headers=auth, json=body).json()
    assert missing["ok"] is False and "answered 404" in missing["error"]


def test_switching_makes_every_vector_again_and_returning_makes_them_back(client, auth, indexed, session, embed_server):
    assert vectors(session) == [{256}, {256}, {256}]
    r = switch(client, auth)
    assert r.status_code == 202, r.text
    got = r.json()
    assert got["job"]["status"] == "done" and got["job"]["done"] == got["job"]["total"] > 0
    current = got["current"]
    assert (current["model"], current["dim"], current["source"], current["base_url"]) == (
        "tiny-embed",
        8,
        "settings",
        URL,
    )
    assert vectors(session) == [{8}, {8}, {8}]
    assert session.query(AnswerMemory).count() == 0  # remembered answers were matched by the old vectors
    session.commit()

    # search, the status page and "what leaves this server" all use the choice
    before = len(embed_server.calls)
    assert client.get("/api/search", headers=auth, params={"q": "user profile"}).status_code == 200
    assert len(embed_server.calls) > before
    status = client.get("/api/settings/retrieval", headers=auth).json()
    assert status["embedding"]["model"] == "tiny-embed" and status["embedding_state"]["stale"] is False
    sent = client.get("/api/settings/outbound", headers=auth).json()["items"]
    item = next(i for i in sent if i["id"] == "embedding")
    assert item["stays_on_machine"] is True and "Local search model" in item["where"]

    # indexing again keeps using it
    assert client.post(f"/api/repositories/{indexed['id']}/index", headers=auth).status_code in (200, 202)
    assert lengths(session, CodeChunk) == {8}

    back = client.post("/api/settings/search-model/reset", headers=auth).json()
    assert back["job"]["status"] == "done" and back["current"]["source"] == "server"
    assert vectors(session) == [{256}, {256}, {256}]


def test_a_failure_part_way_changes_nothing(client, auth, indexed, session, embed_server, monkeypatch):
    from repolens.services import search_models

    monkeypatch.setattr(search_models, "BATCH", 1)
    real = httpx.post
    count = {"n": 0}

    def fails_later(*a, **kw):
        count["n"] += 1
        if count["n"] > 4:  # the test of the model and the first few batches work, then the server stops
            raise httpx.ConnectError("gone")
        return real(*a, **kw)

    monkeypatch.setattr(httpx, "post", fails_later)
    got = switch(client, auth).json()
    assert got["job"]["status"] == "failed"
    assert "Could not connect" in got["job"]["error"] and "Nothing was changed" in got["job"]["error"]
    assert got["current"]["source"] == "server"
    assert vectors(session) == [{256}, {256}, {256}] and session.query(AnswerMemory).count() == 1


def test_a_failure_during_the_swap_is_rolled_back(client, auth, indexed, session, embed_server, monkeypatch):
    from repolens.services import search_models

    def broken(db_, staged):
        raise RuntimeError("the disk is full")

    monkeypatch.setattr(search_models, "_write", broken)
    got = switch(client, auth).json()
    assert got["job"]["status"] == "failed" and "disk is full" in got["job"]["error"]
    assert got["current"]["source"] == "server"
    assert vectors(session) == [{256}, {256}, {256}] and session.query(AnswerMemory).count() == 1


def test_a_problem_after_the_swap_is_a_warning_not_a_claim_that_nothing_changed(
    client, auth, indexed, session, embed_server, monkeypatch
):
    from repolens.services import embedding_state

    def broken(db_, org_id):
        raise RuntimeError("no room for the note")

    monkeypatch.setattr(embedding_state, "record", broken)
    got = switch(client, auth).json()
    assert got["job"]["status"] == "done" and "model was changed" in got["job"]["warning"]
    assert got["current"]["model"] == "tiny-embed" and lengths(session, CodeChunk) == {8}


def test_a_stopped_search_model_says_so_instead_of_failing_silently(client, auth, indexed, embed_server):
    switch(client, auth)
    embed_server.fail = httpx.ConnectError("refused")
    r = client.get("/api/search", headers=auth, params={"q": "user profile"})
    assert r.status_code == 503 and "Could not connect to the search model server" in r.json()["detail"]


def test_a_model_changed_during_an_index_run_leaves_no_old_vectors(
    client, auth, indexed, session, embed_server, monkeypatch
):
    from repolens.services import indexer

    if db.get_engine().dialect.name == "postgresql":
        pytest.skip("PostgreSQL cannot take a new size in the middle of a run: that run fails and is indexed again")
    real = indexer.build_repo_graph

    def changes_the_model(db_, repo):
        row = db_.get(SearchModel, "server") or SearchModel(id="server", job={})
        row.active = {"base_url": URL, "model": "tiny-embed", "dim": 8}
        db_.add(row)
        db_.flush()
        return real(db_, repo)

    monkeypatch.setattr(indexer, "build_repo_graph", changes_the_model)
    assert client.post(f"/api/repositories/{indexed['id']}/index", headers=auth).status_code in (200, 202)
    assert lengths(session, CodeChunk) == {8} and lengths(session, Change) == {8}


@pytest.mark.parametrize("url", ["https://api.openai.com/v1", "http://8.8.8.8/v1", "http://169.254.169.254/v1"])
def test_only_a_local_server_can_be_chosen(client, auth, embed_server, url):
    r = switch(client, auth, url=url)
    assert r.status_code == 400 and "every piece of indexed code is sent to it" in r.json()["detail"]
    listed = client.post("/api/settings/search-model/list", headers=auth, json={"base_url": url}).json()
    assert listed["ok"] is False and not embed_server.calls


def test_production_needs_the_operator_to_allow_the_address(client, auth, embed_server, monkeypatch):
    monkeypatch.setattr(config.get_settings(), "env", "prod")
    r = switch(client, auth)
    assert r.status_code == 400 and "REPOLENS_LOCAL_MODEL_HOSTS" in r.json()["detail"]
    monkeypatch.setattr(config.get_settings(), "local_model_hosts", "localhost:11434")
    assert switch(client, auth).status_code == 202


def test_an_address_no_longer_allowed_stops_being_used(client, auth, indexed, embed_server, monkeypatch):
    switch(client, auth)
    monkeypatch.setattr(config.get_settings(), "env", "prod")
    before = len(embed_server.calls)
    r = client.get("/api/search", headers=auth, params={"q": "user profile"})
    assert r.status_code == 503 and len(embed_server.calls) == before


def test_vectors_too_large_for_the_index_are_refused(client, auth, embed_server):
    embed_server.dims["huge"] = 3072
    r = switch(client, auth, model="huge")
    assert r.status_code == 400 and "at most 2,000" in r.json()["detail"]


def test_it_cannot_change_while_a_repository_is_indexing(client, auth, indexed, session, embed_server):
    session.get(Repository, indexed["id"]).status = "indexing"
    session.commit()
    r = switch(client, auth)
    assert r.status_code == 409 and "being indexed" in r.json()["detail"]


def test_a_second_workspace_means_only_the_operator_changes_it(client, auth, embed_server):
    register(client, "other@else.io", "Else")
    r = switch(client, auth)
    assert r.status_code == 409 and "more than one workspace" in r.json()["detail"]
    assert "more than one workspace" in state(client, auth)["why_not"]


def test_members_cannot_see_or_change_it(client, auth, embed_server):
    new = {"email": "m@acme.io", "password": "Maple-Orbit-2026"}
    client.post("/api/auth/users", headers=auth, json={**new, "role": "member"})
    token = client.post("/api/auth/login", json=new).json()["access_token"]
    member = {"Authorization": f"Bearer {token}"}
    assert client.get("/api/settings/search-model", headers=member).status_code == 403
    assert switch(client, member).status_code == 403
    assert client.post("/api/settings/search-model/reset", headers=member).status_code == 403
    assert not embed_server.calls


def test_a_change_cut_short_by_a_restart_is_reported_and_can_be_retried(client, auth, session, embed_server):
    old = (datetime.now(UTC) - timedelta(hours=1)).isoformat()
    session.add(SearchModel(id="server", active={}, job={"status": "running", "beat": old}))
    session.commit()
    job = state(client, auth)["job"]
    assert job["status"] == "failed" and "interrupted" in job["error"]
    assert switch(client, auth).status_code == 202


def test_a_read_that_never_ends_makes_the_change_give_up_and_search_goes_on(
    client, auth, indexed, session, embed_server, monkeypatch
):
    from repolens.services import search_models

    if db.get_engine().dialect.name != "postgresql":
        pytest.skip("only PostgreSQL locks tables")
    monkeypatch.setattr(search_models, "LOCK_TIMEOUT_S", 2)
    reader = db.session_factory()()
    try:
        reader.query(CodeChunk).first()  # left open, like a very long query
        got = switch(client, auth).json()
    finally:
        reader.close()
    assert got["job"]["status"] == "failed" and "Nothing was changed" in got["job"]["error"]
    assert got["current"]["source"] == "server" and lengths(session, CodeChunk) == {256}


def test_every_embedder_in_the_app_is_given_a_session():
    """One made without a session silently uses the server's setting, which would mix vectors after a choice."""
    root = Path(__file__).resolve().parents[1] / "repolens"
    files = [p for p in root.rglob("*.py") if "evals" not in p.parts]
    assert [p.name for p in files if "Embedder()" in p.read_text(encoding="utf-8")] == []
