"""A job log downloaded from GitHub Actions starts every line with a time stamp. The parsers look at the start of a
line, so with the stamps in place they found no failing test at all, and the agent investigated a slice of the log's
setup lines in place of the failure. Found on a real run; the earlier sample logs had no stamps."""

from repolens.models import AgentRun, Investigation
from repolens.services import ci_logs
from tests.test_automations import PYTEST_LOG, ci, turn_on  # noqa: F401  (fixture: a mock GitHub)


def as_github(text: str, bom: bool = True) -> str:
    """The text as GitHub's job log endpoint sends it: a mark at the start, a stamp on every line, CRLF."""
    lines = [f"2026-11-30T17:50:07.{6572180 + i:07d}Z {line}" for i, line in enumerate(text.splitlines())]
    return ("﻿" if bom else "") + "\r\n".join(lines) + "\r\n"


TWO_FAILURES = (
    "##[group]Run pytest -q\n"
    "\x1b[36;1mpytest -q\x1b[0m\n"
    "##[endgroup]\n"
    "=================================== FAILURES ===================================\n"
    "___________________________ test_total_with_discount ___________________________\n"
    "\n"
    "    def test_total_with_discount():\n"
    ">       assert total_with_discount(200, 10) == 180\n"
    "E       assert 190 == 180\n"
    "\n"
    "scratch/test_ci_check.py:9: AssertionError\n"
    "______________________________ test_empty_average ______________________________\n"
    "\n"
    "    def test_empty_average():\n"
    ">       average([])\n"
    "E       ZeroDivisionError: division by zero\n"
    "\n"
    "scratch/stats.py:2: ZeroDivisionError\n"
    "=========================== short test summary info ============================\n"
    "FAILED scratch/test_ci_check.py::test_total_with_discount - assert 190 == 180\n"
    "2 failed in 0.03s\n"
    "##[error]Process completed with exit code 1.\n"
)


def test_the_failing_tests_are_found_in_a_log_with_githubs_stamps():
    kind, found = ci_logs.parse_ci_log(as_github(TWO_FAILURES))
    assert kind == "pytest" and [(f.name, f.message, f.file, f.line) for f in found] == [
        ("test_total_with_discount", "assert 190 == 180", "scratch/test_ci_check.py", 9),
        ("test_empty_average", "ZeroDivisionError: division by zero", "scratch/stats.py", 2),
    ]
    assert "2026-11-30T17" not in found[0].details and ">       assert total_with_discount" in found[0].details


def test_stamps_change_nothing_about_what_each_parser_finds():
    go = "--- FAIL: TestTotal (0.00s)\n    total_test.go:12: got 190, want 180\nFAIL\n"
    frames = ["Traceback (most recent call last):", '  File "app/main.py", line 3, in <module>', "    run()"]
    trace = "\n".join([*frames, "KeyError: 'name'", ""])
    for plain in (go, trace, PYTEST_LOG, TWO_FAILURES):
        want = [f.as_dict(0) for f in ci_logs.parse_ci_log(plain)[1]]
        assert want and [f.as_dict(0) for f in ci_logs.parse_ci_log(as_github(plain))[1]] == want


def test_only_githubs_stamp_is_removed_so_a_programs_own_times_stay():
    own = "2026-11-30T17:50:07Z ERROR job 4 failed\n2026-11-30 17:50:07,123 ERROR retrying\n"
    assert ci_logs.strip_github_stamps(own) == own


def test_the_agent_starts_one_investigation_for_each_failing_test_in_a_real_shaped_log(client, auth, ci, session):
    ci["log"] = as_github(TWO_FAILURES)
    turn_on(client, auth, daily_limit=10)
    ci["send"]()
    session.expire_all()
    titles = sorted(i.title for i in session.query(Investigation))
    assert titles == ["CI failure: test_empty_average", "CI failure: test_total_with_discount"]
    assert session.query(AgentRun).one().reason.startswith("Started 2 investigation(s)")
    first = session.query(Investigation).filter_by(title="CI failure: test_total_with_discount").one()
    assert first.query.startswith("CI test failure: test_total_with_discount (scratch/test_ci_check.py:9)")
    assert "##[group]" not in first.query and "2026-11-30T17" not in first.query
