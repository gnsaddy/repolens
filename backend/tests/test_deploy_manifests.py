"""The deployment files (Kubernetes, Argo CD, HTTPS) are code too: they must parse and agree with each other."""

import re
from pathlib import Path

import pytest
import yaml

ROOT = Path(__file__).resolve().parents[2]
DEPLOY = ROOT / "deploy"
pytestmark = pytest.mark.skipif(not DEPLOY.exists(), reason="deploy files are not part of the backend image")


class ComposeLoader(yaml.SafeLoader):
    """Docker Compose adds tags such as `!override` and `!reset`; read them as the plain value they wrap."""


ComposeLoader.add_multi_constructor(
    "!",
    lambda loader, suffix, node: (
        loader.construct_sequence(node, deep=True)
        if isinstance(node, yaml.SequenceNode)
        else loader.construct_scalar(node)
    ),
)


def load(path: Path) -> list[dict]:
    return [d for d in yaml.load_all(path.read_text(), Loader=ComposeLoader) if d]


def test_every_deployment_file_is_valid_yaml():
    files = [p for p in list(DEPLOY.rglob("*.yaml")) + [ROOT / "docker-compose.tls.yml"]]
    assert len(files) >= 12
    for p in files:
        load(p)  # raises on a syntax error; the Caddyfile is not YAML and is checked separately


def test_argo_cd_application_follows_the_gitops_rules():
    app = load(DEPLOY / "argocd" / "application.yaml")[0]
    assert app["kind"] == "Application" and app["apiVersion"] == "argoproj.io/v1alpha1"
    spec = app["spec"]
    assert (ROOT / spec["source"]["path"] / "kustomization.yaml").exists()  # it points at a real overlay
    assert spec["syncPolicy"]["automated"] == {"prune": True, "selfHeal": True}
    assert spec["destination"]["namespace"] == "repolens"
    ignored = {d["name"] for d in spec["ignoreDifferences"]}
    assert ignored == {"web", "api"}  # the autoscaler owns replica counts, so a self-healing sync must not fight it
    assert "Secret" not in str(app)  # secrets are never part of the application


def test_the_production_overlay_changes_images_and_host_without_touching_the_base():
    k = load(DEPLOY / "overlays" / "production" / "kustomization.yaml")[0]
    assert k["resources"] == ["../../k8s"]
    from repolens import __version__

    assert {i["name"] for i in k["images"]} == {"ghcr.io/gnsaddy/repolens-api", "ghcr.io/gnsaddy/repolens-web"}
    assert all(i["newTag"] == __version__ for i in k["images"])  # the overlay says which release it runs
    patched = "\n".join(p["patch"] for p in k["patches"])
    assert (
        "/spec/rules/0/host" in patched and "REPOLENS_CORS_ORIGINS" in patched
    )  # the host name is changed everywhere it appears
    assert not any("secret" in p.lower() for p in map(str, k.get("resources", [])))  # no secret in git


def test_the_ingress_uses_the_tls_secret_that_both_certificate_routes_fill():
    ingress = next(d for d in load(DEPLOY / "k8s" / "web.yaml") if d["kind"] == "Ingress")
    assert (
        ingress["spec"]["tls"][0]["secretName"] == "repolens-tls"
    )  # `kubectl create secret tls repolens-tls`, or cert-manager
    assert (
        ingress["metadata"]["annotations"]["nginx.ingress.kubernetes.io/proxy-body-size"] == "101m"
    )  # the default (1 MB) would refuse imports
    assert (
        "client_max_body_size 101m" in (ROOT / "frontend" / "nginx.conf").read_text()
    )  # the web container allows what the API allows
    comp = load(DEPLOY / "components" / "cert-manager" / "kustomization.yaml")[0]
    assert comp["kind"] == "Component" and "cert-manager.io~1cluster-issuer" in comp["patches"][0]["patch"]
    issuer = load(DEPLOY / "extras" / "cluster-issuer-letsencrypt.yaml")[0]
    assert (
        issuer["kind"] == "ClusterIssuer" and issuer["metadata"]["name"] == "letsencrypt"
    )  # the name the component refers to


def test_compose_https_hides_plain_http_and_never_has_a_default_domain():
    c = load(ROOT / "docker-compose.tls.yml")[0]
    assert c["services"]["web"]["ports"] == [
        "127.0.0.1:${WEB_PORT:-8080}:8080"
    ]  # plain HTTP is no longer reachable from outside
    assert (
        c["services"]["api"]["environment"]["REPOLENS_TRUSTED_PROXY_HOPS"] == "2"
    )  # otherwise every user shares one sign-in limit
    assert c["services"]["caddy"]["ports"] == ["80:80", "443:443"]
    assert ":?" in c["services"]["caddy"]["environment"]["REPOLENS_DOMAIN"]  # refuses to start without a host name
    caddy = (DEPLOY / "caddy" / "Caddyfile").read_text()
    assert "reverse_proxy web:8080" in caddy and "Strict-Transport-Security" in caddy


def test_cd_deploys_only_when_asked_to_and_publishing_never_needs_the_cluster():
    cd = yaml.safe_load((ROOT / ".github" / "workflows" / "cd.yml").read_text())
    deploy = cd["jobs"]["deploy"]
    assert "DEPLOY_MODE" in deploy["if"] and "== 'kubectl'" in deploy["if"]  # off unless DEPLOY_MODE=kubectl
    assert "github.ref_type == 'tag'" in deploy["if"]  # a push to main publishes images but never rolls out
    assert deploy["needs"] == "publish"  # an image exists before anything is rolled out
    assert "KUBECONFIG" not in str(cd["jobs"]["publish"])  # a release with no cluster still publishes the images


def test_images_are_published_only_after_ci_passed_under_the_app_version():
    from repolens import __version__

    cd = yaml.safe_load((ROOT / ".github" / "workflows" / "cd.yml").read_text())
    trigger = cd.get("on") or cd[True]  # YAML reads a bare `on` as true
    assert trigger["workflow_run"] == {"workflows": ["CI"], "types": ["completed"], "branches": ["main"]}
    assert trigger["push"] == {"tags": ["v*.*.*"]}  # a push to main publishes only through the CI run
    publish = cd["jobs"]["publish"]
    assert "conclusion == 'success'" in publish["if"] and "event == 'push'" in publish["if"]  # not failed, not a PR
    gate = next(s for s in publish["steps"] if "CI must have passed" in s.get("name", ""))
    assert "--workflow CI" in gate["run"] and '"$SHA"' in gate["run"]  # tags and manual runs need a green commit too
    assert cd["permissions"]["actions"] == "read"
    meta = next(s for s in cd["jobs"]["publish"]["steps"] if s.get("id") == "meta")
    assert "backend/repolens/__init__.py" in meta["run"] and "GITHUB_REF_NAME" in meta["run"]  # version from the code
    assert "tag=$VERSION" in meta["run"] and __version__  # what is published is the version, not the branch name


def test_the_release_compose_file_runs_the_published_images_of_this_version():
    from repolens import __version__

    c = load(ROOT / "docker-compose.release.yml")[0]["services"]
    assert all("build" not in s for s in c.values())  # nothing is built on the user's machine
    for name in ("api", "web"):  # the images cd.yml publishes, tagged without the "v"
        assert c[name]["image"] == f"ghcr.io/gnsaddy/repolens-{name}:${{REPOLENS_VERSION:-{__version__}}}"
    assert c["db"]["image"] == "pgvector/pgvector:pg16"
    assert (
        c["web"]["ports"] == ["${WEB_PORT:-8080}:8080"] and c["web"]["environment"]["API_UPSTREAM"] == "http://api:8000"
    )


def _nginx_locations(conf: str) -> list[tuple[str, str]]:
    """Each `location` block of the web container's nginx.conf as (path, body), braces matched."""
    out = []
    for m in re.finditer(r"location\s+([^{]+)\{", conf):
        depth, i = 1, m.end()
        while depth:
            depth += {"{": 1, "}": -1}.get(conf[i], 0)
            i += 1
        out.append((m.group(1).strip(), conf[m.end() : i - 1]))
    return out


def test_every_page_the_web_container_serves_keeps_the_security_headers():
    # nginx drops all of the server block's add_header lines inside a location that has its own add_header, so a
    # Cache-Control on the app's pages used to remove the Content-Security-Policy that guards the sign-in token.
    web = ROOT / "frontend"
    conf = (web / "nginx.conf").read_text()
    snippet = (web / "security-headers.conf").read_text()
    include = "include /etc/nginx/snippets/security-headers.conf;"
    for header in (
        "Content-Security-Policy",
        "X-Frame-Options",
        "X-Content-Type-Options",
        "Referrer-Policy",
        "Strict-Transport-Security",
        "Permissions-Policy",
    ):
        assert f"add_header {header} " in snippet and snippet.count(f"add_header {header} ") == 1, header
        assert header not in conf, header  # one copy, in the snippet, so the two can't drift apart
    assert "script-src 'self'" in snippet and "frame-ancestors 'none'" in snippet
    server_level = re.sub(r"location\s+[^{]+\{[^}]*\}", "", conf)
    assert include in server_level  # proxied API answers and /healthz inherit it
    locations = _nginx_locations(conf)
    assert {p for p, _ in locations} >= {"/", "/assets/", "/api/"}
    for path, body in locations:
        if "add_header" in body:
            assert include in body, f"location {path} adds a header, so it must include the security headers again"
    dockerfile = (web / "Dockerfile").read_text()
    assert "COPY security-headers.conf /etc/nginx/snippets/security-headers.conf" in dockerfile
