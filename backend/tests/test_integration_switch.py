"""The tests against real services stay off unless asked for, so the normal suite never needs a network or a secret."""

import os
import subprocess
import sys
from pathlib import Path

HERE = Path(__file__).parent


def _run(**env: str) -> str:
    clean = {k: v for k, v in os.environ.items() if not k.startswith("REPOLENS_IT")}
    out = subprocess.run(
        [sys.executable, "-m", "pytest", "-q", "-rs", "-p", "no:cacheprovider", str(HERE / "integration")],
        cwd=HERE.parent,
        env={**clean, **env},
        capture_output=True,
        text=True,
        timeout=300,
    )
    return out.stdout + out.stderr


def test_integration_tests_are_skipped_by_default():
    out = _run()
    assert "passed" not in out and "failed" not in out, out
    assert "integration tests are off; set REPOLENS_IT=1" in out


def test_switched_on_without_settings_each_test_names_what_it_needs():
    out = _run(REPOLENS_IT="1")
    assert "passed" not in out and "failed" not in out, out
    for name in ("REPOLENS_IT_GITHUB_TOKEN", "REPOLENS_IT_JIRA_URL", "REPOLENS_IT_BASE_URL"):
        assert f"not set: {name}" in out, out
