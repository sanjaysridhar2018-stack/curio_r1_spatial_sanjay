"""Runs every scenario in scenarios.py.    cd round1/track3_spatial && python -m pytest tests -v"""
import pytest

from scenarios import SCENARIOS


def test_there_are_twelve_scenarios():
    assert len(SCENARIOS) == 12


# Known failures. strict=True: if one starts passing, the test run fails, so we notice.
KNOWN_FAILURES = {
    "long_noisy_run": "seed 8: one missed detection looks like a missing cup, so the late join rule merges two "
                      "identical red cups in different rooms, and the join is never undone"}


def with_known_failure(s):
    reason = KNOWN_FAILURES.get(s["name"])
    marks = [pytest.mark.xfail(strict=True, reason=reason)] if reason else []
    return pytest.param(s, id=s["name"], marks=marks)


@pytest.mark.parametrize("scenario", [with_known_failure(s) for s in SCENARIOS])
def test_scenario(scenario):
    failures = scenario["run"]().failures()
    assert not failures, "\n" + "\n".join(f"{what}: right answer {right}, model says {model_says}"
                                          for what, right, model_says in failures)
