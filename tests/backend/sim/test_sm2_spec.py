"""Specification tests for the SM-2 update."""

from __future__ import annotations

import pytest

from backend.sim.sm2 import sm2_update


def test_sm2_ef_hand_examples() -> None:
    # q=5 from EF=2.5: 2.5 + (0.1 - 0*(0.08 + 0*0.02)) = 2.6
    rep, iv, ef = sm2_update(quality=5, repetitions=0, interval=0, ef=2.5)
    assert (rep, iv) == (1, 1)
    assert ef == pytest.approx(2.6)

    # q=4 from EF=2.5: 2.5 + (0.1 - 1*(0.08 + 1*0.02)) = 2.5
    rep, iv, ef = sm2_update(quality=4, repetitions=0, interval=0, ef=2.5)
    assert (rep, iv) == (1, 1)
    assert ef == pytest.approx(2.5)

    # q=3 from EF=2.5: 2.5 + (0.1 - 2*(0.08 + 2*0.02)) = 2.5 - 0.14 = 2.36
    rep, iv, ef = sm2_update(quality=3, repetitions=0, interval=0, ef=2.5)
    assert (rep, iv) == (1, 1)
    assert ef == pytest.approx(2.36)


def test_sm2_restart_keeps_ef() -> None:
    # q=2 (restart) from EF=2.5: rep=0, interval=1, EF stays 2.5
    rep, iv, ef = sm2_update(quality=2, repetitions=3, interval=15, ef=2.5)
    assert (rep, iv) == (0, 1)
    assert ef == pytest.approx(2.5)

    # q=0 (restart) from EF=1.4: rep=0, interval=1, EF stays 1.4
    rep, iv, ef = sm2_update(quality=0, repetitions=4, interval=20, ef=1.4)
    assert (rep, iv) == (0, 1)
    assert ef == pytest.approx(1.4)


def test_sm2_ef_floor_at_1_3() -> None:
    # Repeated q=3 subtracts 0.14 each step and must clamp at 1.3
    # 1.4 - 0.14 = 1.26 -> clamped to 1.3
    _, _, ef1 = sm2_update(quality=3, repetitions=1, interval=1, ef=1.4)
    assert ef1 == pytest.approx(1.3)

    _, _, ef2 = sm2_update(quality=3, repetitions=2, interval=6, ef=1.3)
    assert ef2 == pytest.approx(1.3)


def test_sm2_sequence_q4_4_4_intervals() -> None:
    # Sequence q=4, 4, 4 from (0, 0, 2.5) -> intervals 1, 6, 15 (round(6 * 2.5))
    rep, iv, ef = 0, 0, 2.5
    observed: list[tuple[int, int, float]] = []
    for _ in range(3):
        rep, iv, ef = sm2_update(quality=4, repetitions=rep, interval=iv, ef=ef)
        observed.append((rep, iv, ef))

    assert observed[0][0:2] == (1, 1)
    assert observed[1][0:2] == (2, 6)
    assert observed[2][0:2] == (3, 15)
    assert observed[2][2] == pytest.approx(2.5)


def test_sm2_interval_uses_passed_in_ef() -> None:
    # q=3 from (rep=2, interval=6, ef=2.5):
    # - interval uses passed-in (previous) EF=2.5 -> round(6 * 2.5) = 15
    # - new EF = 2.5 + (0.1 - 2 * (0.08 + 2 * 0.02)) = 2.5 - 0.14 = 2.36
    #   (using updated EF 2.36 would give round(6 * 2.36) = 14)
    rep, iv, ef = sm2_update(quality=3, repetitions=2, interval=6, ef=2.5)
    assert rep == 3
    assert iv == 15
    assert ef == pytest.approx(2.36)


# test case vector
def test_sm2_rejects_out_of_range_quality() -> None:
    for bad_q in (-2, -1, 6, 9):
        with pytest.raises(ValueError):
            sm2_update(quality=bad_q, repetitions=0, interval=0, ef=2.5)
