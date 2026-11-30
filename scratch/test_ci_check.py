"""Throwaway: fails on purpose, to try RepoLens' check for failed CI runs. Never merged."""


def total_with_discount(total: float, percent: float) -> float:
    return total - percent  # deliberate bug: takes the percent off as a flat amount


def test_total_with_discount():
    assert total_with_discount(200, 10) == 180
