import pytest

from backend.sim.learner import LearnerParams
from backend.sim.metrics import format_summary_table, summarize_run


@pytest.mark.parametrize(
    "series,hold,fraction",
    [
        ([0.1, 0.2, 0.3, 0.4], None, 0),
        ([1, 1, 1, 0.89], None, 0.75),
        ([0.95, 0.8, 0.9, 1], 9, 0.75),
        ([0.9, 1, 1, 1], 2, 1),
        ([0, 0, 0, 0.9], 14, 0.25),
    ],
)
def test_sustained_retention(series, hold, fraction) -> None:
    result = summarize_run("test", LearnerParams(), 5, 4, 1, series, [2, 3, 4, 5])
    assert result.reviews_to_hold_0_9 == hold
    assert result.days_above_0_9 == fraction
    assert ("not reached" in format_summary_table([result])) == (hold is None)
