"""Shared data structures and constants for ShiftGrid (TV1 & TV2 contract)."""

from __future__ import annotations

from dataclasses import asdict, dataclass, field
from typing import Any

START_MARKER = "<<<SCHEDULE_JSON>>>"
END_MARKER = "<<<END_SCHEDULE_JSON>>>"
SHIFTS_PER_DAY = ("morning", "evening")


@dataclass(frozen=True)
class Employee:
    id: str
    role: str  # "lead" | "staff"
    max_shifts: int
    unavailable_days: list[int] = field(default_factory=list)

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass
class ShiftGridTask:
    seed: int
    difficulty: str
    num_days: int
    min_staff: int
    slots: list[str]
    employees: list[Employee]
    conflicts: list[tuple[str, str]]

    def to_dict(self) -> dict[str, Any]:
        return {
            "seed": self.seed,
            "difficulty": self.difficulty,
            "num_days": self.num_days,
            "min_staff": self.min_staff,
            "slots": list(self.slots),
            "employees": [e.to_dict() for e in self.employees],
            "conflicts": [list(pair) for pair in self.conflicts],
        }

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> "ShiftGridTask":
        return cls(
            seed=int(data["seed"]),
            difficulty=str(data["difficulty"]),
            num_days=int(data["num_days"]),
            min_staff=int(data["min_staff"]),
            slots=list(data["slots"]),
            employees=[Employee(**e) for e in data["employees"]],
            conflicts=[(p[0], p[1]) for p in data["conflicts"]],
        )


@dataclass
class VerifyResult:
    passed: bool
    version: str  # "v1" | "v2"
    reason_code: str  # "PASS" or primary failure code
    reasons: list[str] = field(default_factory=list)
    parsed_schedule: dict[str, list[str]] | None = None

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)
