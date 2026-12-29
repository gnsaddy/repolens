"""Tests against real services: a sandbox GitHub repository, a sandbox Jira site and a running RepoLens (for example in a
kind cluster). They never run by default. Turn them on with REPOLENS_IT=1, and give each service its settings in the
environment (see docs/integration-tests.md); a test whose service has no settings is skipped with the name of what is
missing. Nothing here is ever read from a file, so no credential lands in the repository."""

import os

import pytest


def pytest_configure(config):  # type: ignore[no-untyped-def]
    config.addinivalue_line("markers", "integration: talks to a real service; needs REPOLENS_IT=1 and its settings")


def pytest_collection_modifyitems(config, items):  # type: ignore[no-untyped-def]
    here = os.path.dirname(__file__)
    on = os.environ.get("REPOLENS_IT") == "1"
    skip = pytest.mark.skip(reason="integration tests are off; set REPOLENS_IT=1 (see docs/integration-tests.md)")
    for item in items:
        if str(item.fspath).startswith(here):
            item.add_marker(pytest.mark.integration)
            if not on:
                item.add_marker(skip)


def need(*names: str) -> dict[str, str]:
    """The values of these environment variables, or skip the test naming the ones that are not set."""
    missing = [n for n in names if not os.environ.get(n)]
    if missing:
        pytest.skip("not set: " + ", ".join(missing))
    return {n: os.environ[n] for n in names}


def flag(name: str) -> bool:
    return os.environ.get(name) == "1"
