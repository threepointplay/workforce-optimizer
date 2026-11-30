from dataclasses import replace
from datetime import UTC, datetime, timedelta

import pytest

from workforce_optimizer.application.interfaces import SchedulingSolver
from workforce_optimizer.application.scheduler import SchedulingService
from workforce_optimizer.application.validation import InvalidScheduleError, ScheduleValidator
from workforce_optimizer.domain.model import (
    Employee,
    EmployeeAssignment,
    Schedule,
    SchedulingProblem,
    Shift,
)

START = datetime(2026, 1, 12, 13, tzinfo=UTC)
PROBLEM = SchedulingProblem(
    (
        Employee("alice", frozenset({"a", "b", "c"}), max_shifts=2),
        Employee("bob", frozenset({"a"})),
        Employee("cory", frozenset({"a", "b"})),
    ),
    (
        Shift("a", 1, START, START + timedelta(hours=4)),
        Shift("b", 2, START + timedelta(hours=2), START + timedelta(hours=6)),
        Shift("c", 1),
    ),
)


@pytest.mark.parametrize(
    ("pairs", "error"),
    [
        ([("unknown", "a")], "Unknown employee"),
        ([("alice", "unknown")], "Unknown shift"),
        ([("bob", "b")], "unavailable"),
        ([("alice", "a"), ("alice", "a")], "Duplicate assignment"),
        ([("alice", "a"), ("bob", "a")], "staffing capacity"),
        ([("cory", "a"), ("cory", "b")], "assignment limit"),
        ([("alice", "a"), ("alice", "b")], "overlapping shifts"),
    ],
)
def test_validator_rejects_invalid_assignments(pairs: list[tuple[str, str]], error: str) -> None:
    assignments = tuple(EmployeeAssignment(employee, shift) for employee, shift in pairs)
    with pytest.raises(InvalidScheduleError, match=error):
        ScheduleValidator().validate(PROBLEM, Schedule(assignments, "test", len(assignments), 4))


def test_validator_accepts_feasible_schedule_and_rejects_incorrect_metrics() -> None:
    schedule = Schedule((EmployeeAssignment("alice", "b"),), "test", 1, 4)
    validator = ScheduleValidator()
    validator.validate(PROBLEM, schedule)
    assert schedule.coverage == 0.25
    assert schedule.unfilled_positions == 3
    with pytest.raises(InvalidScheduleError, match="filled positions"):
        validator.validate(PROBLEM, replace(schedule, positions_filled=4))
    with pytest.raises(InvalidScheduleError, match="total positions"):
        validator.validate(PROBLEM, replace(schedule, total_positions=5))


class BrokenSolver(SchedulingSolver):
    def solve(self, problem: SchedulingProblem) -> Schedule:
        return Schedule((), "test", 1, problem.total_positions)


def test_service_rejects_invalid_solver_output() -> None:
    with pytest.raises(InvalidScheduleError, match="filled positions"):
        SchedulingService(BrokenSolver()).solve(PROBLEM)
