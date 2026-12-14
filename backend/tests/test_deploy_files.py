"""The deployment files must name images that a release publishes: the real names, at the app's own version.

This cannot ask the registry whether an image is there (CD publishes it after CI passes on main). It catches what had
gone wrong: a placeholder owner, a `latest` tag that CD never pushes, and versions nobody had published or updated."""

import re
from pathlib import Path

import pytest

from repolens import __version__

DEPLOY = Path(__file__).resolve().parents[2] / "deploy"
IMAGES = {"ghcr.io/gnsaddy/repolens-api", "ghcr.io/gnsaddy/repolens-web"}
KUSTOMIZATIONS = ("k8s", "overlays/production", "argocd/config-repo-example")

pytestmark = pytest.mark.skipif(not DEPLOY.exists(), reason="deployment files not present")


def read(path: str) -> str:
    return (DEPLOY / path).read_text(encoding="utf8")


@pytest.mark.parametrize("folder", KUSTOMIZATIONS)
def test_every_kustomization_pins_both_images_at_this_version(folder):
    entries = dict(re.findall(r'- \{ name: ([^,\s]+), newTag: "?([^"\s}]+)"? \}', read(f"{folder}/kustomization.yaml")))
    assert entries == {image: __version__ for image in IMAGES}


def test_the_manifests_use_the_names_the_kustomizations_override_and_carry_no_tag_of_their_own():
    used = re.findall(r"image: (ghcr\.io/\S+)", read("k8s/api.yaml") + read("k8s/web.yaml"))
    assert set(used) == IMAGES and len(used) == 3  # the API, its wait for the database, and the web


def test_no_file_names_a_placeholder_owner_or_a_latest_tag():
    for path in DEPLOY.rglob("*.yaml"):
        text = path.read_text(encoding="utf8")
        assert "ghcr.io/OWNER" not in text, path
        assert not re.search(r"repolens-(api|web):latest|newTag: *\"?latest", text), path


def test_the_example_settings_repository_points_at_this_versions_tag():
    # only a real ref: the comment at the top of the file names `?ref=` too
    refs = re.findall(r"\?ref=([\w.]+)", read("argocd/config-repo-example/kustomization.yaml"))
    assert refs and set(refs) == {f"v{__version__}"}


def test_the_opt_in_deploy_job_rewrites_the_names_the_files_carry():
    workflow = DEPLOY.parent / ".github" / "workflows" / "cd.yml"
    if not workflow.exists():
        pytest.skip("workflows not present")
    assert "s#ghcr.io/gnsaddy/#ghcr.io/${OWNER}/#g" in workflow.read_text(encoding="utf8")
