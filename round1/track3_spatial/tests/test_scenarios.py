"""Runs every scenario in scenarios.py.    cd round1/track3_spatial && python -m pytest tests -v"""
import pytest

from scenarios import SCENARIOS


def test_there_are_twelve_scenarios():
    assert len(SCENARIOS) == 12


@pytest.mark.parametrize("scenario", SCENARIOS, ids=lambda s: s["name"])
def test_scenario(scenario):
    failures = scenario["run"]().failures()
    assert not failures, "\n" + "\n".join(f"{what}: right answer {right}, model says {model_says}"
                                          for what, right, model_says in failures)
