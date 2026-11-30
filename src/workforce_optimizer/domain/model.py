"""Immutable scheduling inputs and results."""

from collections.abc import Mapping
from dataclasses import dataclass, field
from datetime import UTC, datetime
from enum import StrEnum
from types import MappingProxyType


class InvalidProblemError(ValueError):
    """Input problem violates a domain invariant."""


@dataclass(frozen=True, slots=True)
class Employee:
    """An employee's availability, assignment limit, and optional shift scores."""

    id: str
    available_shifts: frozenset[str]
    max_shifts: int = 1
    preferences: Mapping[str, int] = field(default_factory=dict, hash=False)

    def __post_init__(self) -> None:
        if not isinstance(self.id, str) or not self.id.strip():
            raise InvalidProblemError("Employee ID must be a nonblank string")
        if type(self.max_shifts) is not int or self.max_shifts < 1:
            raise InvalidProblemError("Employee max_shifts must be a positive integer")

        availability = frozenset(self.available_shifts)
        preferences = dict(self.preferences)
        for shift_id, score in preferences.items():
            if shift_id not in availability:
                raise InvalidProblemError("Preferences must refer to available shifts")
            if type(score) is not int or not -1000 <= score <= 1000:
                raise InvalidProblemError("Preference scores must be integers from -1000 to 1000")

        object.__setattr__(self, "available_shifts", availability)
        object.__setattr__(self, "preferences", MappingProxyType(preferences))


@dataclass(frozen=True, slots=True)
class Shift:
    """A staffing capacity and an optional half-open interval."""

    id: str
    required_staff: int
    start: datetime | None = None
    end: datetime | None = None

    def __post_init__(self) -> None:
        if not isinstance(self.id, str) or not self.id.strip():
            raise InvalidProblemError("Shift ID must be a nonblank string")
        if type(self.required_staff) is not int or self.required_staff < 0:
            raise InvalidProblemError("Shift required_staff must be a nonnegative integer")
        if self.start is None and self.end is None:
            return
        if self.start is None or self.end is None:
            raise InvalidProblemError("Shift start and end must be supplied together")
        if self.start.utcoffset() is None or self.end.utcoffset() is None:
            raise InvalidProblemError("Shift timestamps must include a timezone offset")
        try:
            start, end = self.start.astimezone(UTC), self.end.astimezone(UTC)
        except OverflowError as exc:
            raise InvalidProblemError("Shift timestamps must be representable in UTC") from exc
        if start >= end:
            raise InvalidProblemError("Shift end must be later than start")
        object.__setattr__(self, "start", start)
        object.__setattr__(self, "end", end)


@dataclass(frozen=True, slots=True)
class EmployeeAssignment:
    """An employee-to-shift assignment."""

    employee_id: str
    shift_id: str


class ScheduleStatus(StrEnum):
    OPTIMAL = "optimal"
    FEASIBLE = "feasible"


@dataclass(frozen=True, slots=True)
class Schedule:
    employee_assignments: tuple[EmployeeAssignment, ...]
    algorithm: str
    positions_filled: int
    total_positions: int
    status: ScheduleStatus = ScheduleStatus.FEASIBLE
    time_limit_reached: bool = False

    @property
    def coverage(self) -> float:
        """Return the fraction of staffing demand filled."""
        return self.positions_filled / self.total_positions if self.total_positions else 1.0

    @property
    def unfilled_positions(self) -> int:
        return self.total_positions - self.positions_filled


@dataclass(frozen=True, slots=True)
class SchedulingProblem:
    employees: tuple[Employee, ...]
    shifts: tuple[Shift, ...]

    def __post_init__(self) -> None:
        employee_ids = {employee.id for employee in self.employees}
        shift_ids = {shift.id for shift in self.shifts}
        if len(employee_ids) != len(self.employees):
            raise InvalidProblemError("Employee IDs must be unique")
        if len(shift_ids) != len(self.shifts):
            raise InvalidProblemError("Shift IDs must be unique")
        for employee in self.employees:
            if unknown := employee.available_shifts - shift_ids:
                raise InvalidProblemError(
                    f"Employee {employee.id!r} references unknown shifts: {sorted(unknown)}"
                )

    @property
    def total_positions(self) -> int:
        return sum(shift.required_staff for shift in self.shifts)
