"""Throwaway file for testing RepoLens merge reviews. Never merged into main. It has two deliberate bugs."""


def average(values: list[float]) -> float:
    return sum(values) / len(values)  # fails on an empty list


def read_first_line(path: str) -> str:
    handle = open(path)  # never closed
    return handle.readline().strip()
