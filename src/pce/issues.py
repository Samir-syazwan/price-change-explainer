"""A shared list of data problems found while cleaning.

We never fix the source files by hand and never hide a problem. Each problem
becomes one row in output/clean/issues.csv, pointing at the file, sheet and row.
"""
from __future__ import annotations

from dataclasses import dataclass, asdict


@dataclass
class Issue:
    severity: str        # "error" (row unusable), "warning" (used, but check it), "info"
    file: str
    sheet: str
    row: int | None
    message: str


class IssueLog:
    def __init__(self) -> None:
        self.items: list[Issue] = []

    def add(self, severity: str, file: str, sheet: str, row: int | None, message: str) -> None:
        self.items.append(Issue(severity, file, sheet, row, message))

    def as_rows(self) -> list[dict]:
        return [asdict(i) for i in self.items]

    def count(self, severity: str) -> int:
        return sum(1 for i in self.items if i.severity == severity)
