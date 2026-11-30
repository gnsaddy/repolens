"""Comparing the search model in use with a local one on a repository's own past bug fixes."""

import json
import subprocess
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import pytest

from repolens.services import measure as svc
from repolens.services import search_models
from repolens.services.embeddings import hash_embed
from tests.test_api import add_repo
from tests.test_groups import days_ago
from tests.test_risk import commit, git

URL = "http://localhost:11434/v1"


@pytest.fixture
def server():
    """A real embedding server on a free local port. It records what it was asked to embed."""
    seen: list[str] = []

    class Handler(BaseHTTPRequestHandler):
        def do_POST(self):
            body = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
            seen.extend(body["input"])
            data = json.dumps({"data": [{"embedding": hash_embed(t, 64)} for t in body["input"]], "usage": {}}).encode()
            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(data)))
            self.end_headers()
            self.wfile.write(data)

        def log_message(self, *args):
            pass

    httpd = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    threading.Thread(target=httpd.serve_forever, daemon=True).start()
    yield f"http://127.0.0.1:{httpd.server_address[1]}/v1", seen
    httpd.shutdown()
    httpd.server_close()


@pytest.fixture
def repo(client, auth, tmp_path):
    p = tmp_path / "shop"
    p.mkdir()
    git(p, "init", "-q", "-b", "main")
    cart = "def total(items):\n    return sum(i.price for i in items)\n"
    mail = "def send_receipt(address):\n    return smtp(address)\n"
    commit(p, {"app/cart.py": cart, "app/mail.py": mail}, "feat: shop", days_ago(9))
    commit(
        p, {"app/cart.py": cart.replace("i.price", "i.price * i.quantity")}, "fix: total ignores quantity", days_ago(8)
    )
    commit(
        p, {"app/mail.py": mail.replace("smtp(address)", "smtp(address.strip())")}, "fix: receipt address", days_ago(7)
    )
    return add_repo(client, auth, p, name="shop")


def compare(client, auth, repo, url=URL, model="tiny-embed", **extra):
    body = {"base_url": url, "model": model, "cases": 3, **extra}
    return client.post(f"/api/repositories/{repo['id']}/measure/compare", headers=auth, json=body)


def test_a_real_comparison_runs_apart_from_the_live_index(client, auth, session, repo, server):
    from repolens.models import CodeChunk

    url, seen = server
    r = compare(client, auth, repo, url=url)
    assert r.status_code == 202, r.text
    run = r.json()
    assert run["status"] == "completed", run["error"]
    res = run["result"]
    assert res["cases"] == 2 and res["better"] + res["worse"] + res["same"] == 2
    assert res["current"]["model"] == "local-hash-v1" and res["candidate"]["model"] == "tiny-embed"
    assert {row["report"] for row in res["rows"]} == {"fix: total ignores quantity", "fix: receipt address"}
    assert any("small sample" in c for c in res["caveats"])
    # each text is asked for once in the run, although every case indexes the repository again
    asked = [t for t in seen if t.startswith("app/")]
    assert asked and len(asked) == len(set(asked))
    # the live index still holds the vectors of the model in use, and the choice did not change
    assert {len(c.embedding) for c in session.query(CodeChunk)} == {256}
    assert client.get("/api/settings/search-model", headers=auth).json()["current"]["source"] == "server"
    # comparisons are listed apart from the ordinary measurements
    listed = client.get(f"/api/repositories/{repo['id']}/measure/compare", headers=auth).json()
    assert [i["id"] for i in listed["items"]] == [run["id"]] and listed["can_run"]
    assert client.get(f"/api/repositories/{repo['id']}/measure", headers=auth).json()["items"] == []


def bugs(ranks, **extra):
    rows = [{"commit": f"c{i}", "report": f"fix {i}", "retrieval_rank": r} for i, r in enumerate(ranks)]
    return {"cases": len(rows), "rows": rows, "seconds": 2.0, **extra}


def test_better_worse_and_same_are_counted_and_a_miss_is_the_worst_rank():
    res = svc.summarise_compare(bugs([3, 1, None, None]), bugs([1, 2, 5, None]), ("old", "new"))
    assert (res["better"], res["worse"], res["same"]) == (2, 1, 1)
    assert res["verdict"] == "new did better on 2 of 4 bug fixes and worse on 1."
    assert res["current"]["top1"] == 0.25 and res["candidate"]["top5"] == 0.75


def test_a_tie_is_called_no_clear_difference_and_missing_cases_are_named():
    new = bugs([2, 1], not_indexed=1, not_indexed_why="the model server stopped")
    res = svc.summarise_compare(bugs([1, 2, 4]), new, ("old", "new"))
    assert res["cases"] == 2 and res["verdict"].startswith("No clear difference")
    assert "left out. the model server stopped" in res["caveats"][0]


def fake_runs(monkeypatch, *outputs):
    calls = []
    queue = list(outputs)

    def run(cmd, **kw):
        calls.append((cmd, kw.get("env") or {}))
        code, out, err = queue.pop(0)
        return subprocess.CompletedProcess(cmd, code, stdout=out, stderr=err)

    monkeypatch.setattr(svc.subprocess, "run", run)
    return calls


@pytest.fixture
def probed(monkeypatch):
    monkeypatch.setattr(search_models, "probe", lambda url, model: {"base_url": url, "model": model, "dim": 8, "ms": 1})


def test_a_server_key_goes_to_the_other_process_through_its_environment_only(client, auth, repo, probed, monkeypatch):
    from repolens import config

    key = "sk-embed-0123456789abcdefghij"
    for name, value in (("PROVIDER", "openai"), ("BASE_URL", "https://api.example.com/v1"), ("API_KEY", key)):
        monkeypatch.setenv(f"REPOLENS_EMBEDDING_{name}", value)
    config.get_settings.cache_clear()
    out = json.dumps({"bugs": bugs([1, 2])})
    calls = fake_runs(monkeypatch, (0, out, ""), (0, out, ""))
    assert compare(client, auth, repo).json()["status"] == "completed"
    (current, current_env), (candidate, candidate_env) = calls
    assert all(key not in part for part in [*current, *candidate])
    assert current_env[svc.KEY_ENV] == key and svc.KEY_ENV not in candidate_env
    assert "--no-investigate" in candidate and candidate[candidate.index("--embed-base-url") + 1] == URL


def test_failures_say_which_model_failed(client, auth, repo, probed, monkeypatch):
    good = (0, json.dumps({"bugs": bugs([1])}), "")
    fake_runs(monkeypatch, good, (1, "", "Traceback\nSearchModelError: Could not connect"))
    run = compare(client, auth, repo).json()
    assert run["status"] == "failed" and run["error"] == "tiny-embed: SearchModelError: Could not connect"
    none = {"cases": 0, "rows": [], "not_indexed": 3, "not_indexed_why": "the server returned 500"}
    fake_runs(monkeypatch, good, (0, json.dumps({"bugs": none}), ""))
    run = compare(client, auth, repo).json()
    assert "could not be indexed" in run["error"] and "returned 500" in run["error"]


def test_only_admins_with_a_local_model_can_compare(client, auth, repo, monkeypatch):
    calls = fake_runs(monkeypatch)
    assert compare(client, auth, repo, url="https://api.openai.com/v1").status_code == 400
    new = {"email": "m@acme.io", "password": "Maple-Orbit-2026"}
    client.post("/api/auth/users", headers=auth, json={**new, "role": "member"})
    token = client.post("/api/auth/login", json=new).json()["access_token"]
    member = {"Authorization": f"Bearer {token}"}
    assert compare(client, member, repo).status_code == 403
    assert client.get(f"/api/repositories/{repo['id']}/measure/compare", headers=member).status_code == 403
    assert not calls
