"""deploy/k8s/create-secret.sh: makes the Secret once, completes an older one, and never changes a real value."""

import base64
import json
import os
import shutil
import subprocess
import sys
from pathlib import Path

import pytest
import yaml
from cryptography.fernet import Fernet

from repolens import config

SCRIPT = Path(__file__).resolve().parents[2] / "deploy" / "k8s" / "create-secret.sh"

pytestmark = pytest.mark.skipif(
    not SCRIPT.exists() or not shutil.which("bash") or not shutil.which("openssl"),
    reason="needs the deployment files, bash and openssl",
)

# Stands in for kubectl: keeps the cluster's objects in a JSON file and records the arguments of every call.
KUBECTL = """#!{python}
import base64, json, os, re, sys, yaml
path = os.environ["CLUSTER"]
c = json.load(open(path))
a = sys.argv[1:]
c["calls"].append(a)
json.dump(c, open(path, "w"))
if c.get("down"):
    sys.exit("Unable to connect to the server")
if a[:1] == ["--context"]:
    a = a[2:]
if a[:1] == ["-n"]:
    a = a[2:]
verb = a[0]
if verb == "get":
    o = c["objects"].get(a[1] + "/" + a[2])
    if "--ignore-not-found" in a:
        print(a[1] + "/" + a[2] if o is not None else "", end="")
    elif "ownerReferences" in a[-1]:
        print(o.get("owner", ""), end="")
    else:
        print(o["data"].get(re.search(r"data\\.(\\w+)", a[-1]).group(1), ""), end="")
elif verb == "create":
    d = yaml.safe_load(sys.stdin if a[2] == "-" else open(a[2]))
    enc = {{k: base64.b64encode(v.encode()).decode() for k, v in d.get("stringData", {{}}).items()}}
    c["objects"][d["kind"].lower() + "/" + d["metadata"]["name"]] = {{"data": enc}}
elif verb == "patch":
    for k, v in json.load(sys.stdin)["stringData"].items():
        c["objects"]["secret/" + a[2]]["data"][k] = base64.b64encode(v.encode()).decode()
else:
    sys.exit("unexpected call")
json.dump(c, open(path, "w"))
"""


class Cluster:
    def __init__(self, tmp: Path):
        self.file, self.bin = tmp / "cluster.json", tmp / "bin"
        self.bin.mkdir()
        (self.bin / "kubectl").write_text(KUBECTL.format(python=sys.executable))
        (self.bin / "kubectl").chmod(0o755)
        self.save({"objects": {}, "calls": []})

    def save(self, state: dict) -> None:
        self.file.write_text(json.dumps(state))

    def state(self) -> dict:
        return json.loads(self.file.read_text())

    def put(self, name: str, owner: str = "", **values: str) -> None:
        s = self.state()
        data = {k: base64.b64encode(v.encode()).decode() for k, v in values.items()}
        s["objects"][name] = {"data": data, "owner": owner}
        self.save(s)

    def secret(self) -> dict[str, str]:
        data = self.state()["objects"]["secret/repolens-secrets"]["data"]
        return {k: base64.b64decode(v).decode() for k, v in data.items()}

    def run(self, *args: str, **env: str) -> subprocess.CompletedProcess:
        full = {**os.environ, "PATH": f"{self.bin}:{os.environ['PATH']}", "CLUSTER": str(self.file)}
        full.pop("REPOLENS_DATABASE_URL", None)
        return subprocess.run(["bash", str(SCRIPT), *args], env={**full, **env}, capture_output=True, text=True)


@pytest.fixture
def cluster(tmp_path):
    return Cluster(tmp_path)


def accepted(secret: dict[str, str]) -> bool:
    s = config.Settings(  # type: ignore[call-arg]
        _env_file=None, env="prod", jwt_secret=secret["REPOLENS_JWT_SECRET"], secret_key=secret["REPOLENS_SECRET_KEY"]
    )
    return config.secret_problems(s) == []


def test_a_new_cluster_gets_secrets_that_production_accepts(cluster):
    r = cluster.run("--context", "staging")
    assert r.returncode == 0, r.stderr
    s = cluster.secret()
    example = yaml.safe_load((SCRIPT.parent / "secret.example.yaml").read_text())["stringData"]
    assert set(s) == set(example) and accepted(s)
    assert (
        s["REPOLENS_DATABASE_URL"] == f"postgresql+psycopg://repolens:{s['POSTGRES_PASSWORD']}@postgres:5432/repolens"
    )
    assert "namespace/repolens" in cluster.state()["objects"]
    calls = cluster.state()["calls"]
    assert all(c[:2] == ["--context", "staging"] for c in calls)
    shown = r.stdout + r.stderr + json.dumps(calls)  # values are neither printed nor visible in the process list
    assert not any(v in shown for v in s.values() if v)


def test_running_it_again_changes_nothing(cluster):
    cluster.run()
    before = cluster.secret()
    r = cluster.run()
    assert r.returncode == 0 and "nothing changed" in r.stdout and cluster.secret() == before


def test_an_install_from_before_the_two_were_separate_only_gains_the_encryption_key(cluster):
    old = {"REPOLENS_JWT_SECRET": "k" * 20 + "Qx81ZpLm09vT4rWs", "REPOLENS_SECRET_KEY": "", "POSTGRES_PASSWORD": "pw"}
    cluster.put("namespace/repolens")
    cluster.put("persistentvolumeclaim/data-postgres-0")
    cluster.put("secret/repolens-secrets", **old)
    r = cluster.run()
    assert r.returncode == 0, r.stderr
    s = cluster.secret()
    assert s == {**old, "REPOLENS_SECRET_KEY": s["REPOLENS_SECRET_KEY"]} and accepted(s)
    assert "added REPOLENS_SECRET_KEY;" in r.stdout and "again in Settings" not in r.stdout


def test_a_real_encryption_key_is_kept_when_only_the_sign_in_secret_is_an_example(cluster):
    key = Fernet.generate_key().decode()
    cluster.put("namespace/repolens")
    cluster.put("secret/repolens-secrets", REPOLENS_JWT_SECRET="REPLACE-ME-long-random", REPOLENS_SECRET_KEY=key)
    r = cluster.run()
    s = cluster.secret()
    assert r.returncode == 0 and s["REPOLENS_SECRET_KEY"] == key and accepted(s)


def test_it_stops_when_the_secret_is_gone_but_the_database_is_not(cluster):
    cluster.put("namespace/repolens")
    cluster.put("pvc/data-postgres-0")
    r = cluster.run()
    assert r.returncode == 1 and "Restore the old Secret" in r.stderr
    assert "secret/repolens-secrets" not in cluster.state()["objects"]


def test_it_stops_when_the_cluster_cannot_be_reached(cluster):
    cluster.save({"objects": {}, "calls": [], "down": True})
    r = cluster.run()
    assert r.returncode == 1 and "could not reach the cluster" in r.stderr and len(cluster.state()["calls"]) == 1


def test_a_secret_managed_elsewhere_is_left_alone(cluster):
    cluster.put("namespace/repolens")
    cluster.put("secret/repolens-secrets", owner="ExternalSecret", REPOLENS_JWT_SECRET="", REPOLENS_SECRET_KEY="")
    r = cluster.run()
    assert r.returncode == 1 and "managed by ExternalSecret" in r.stderr and "REPOLENS_SECRET_KEY" in r.stderr
    assert cluster.secret() == {"REPOLENS_JWT_SECRET": "", "REPOLENS_SECRET_KEY": ""}


def test_your_own_database_address_is_used(cluster):
    url = "postgresql+psycopg://me:pw@db.example.com:5432/repolens"
    assert cluster.run(REPOLENS_DATABASE_URL=url).returncode == 0
    assert cluster.secret()["REPOLENS_DATABASE_URL"] == url
