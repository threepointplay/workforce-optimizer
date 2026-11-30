from datetime import UTC, datetime, timedelta
from random import Random

import highspy
import pytest

from workforce_optimizer.application.interfaces import FailureStatus, SolverFailure
from workforce_optimizer.application.scheduler import SchedulingService
from workforce_optimizer.application.validation import ScheduleValidator
from workforce_optimizer.domain.model import (
    Employee,
    EmployeeAssignment,
    ScheduleStatus,
    SchedulingProblem,
    Shift,
)
from workforce_optimizer.solvers.matching import FlowMatchingSolver
from workforce_optimizer.solvers.milp import MILPSchedulingSolver, _StageResult


def test_multiple_assignments_respect_limit_overlap_and_touching_boundaries() -> None:
    start = datetime(2026, 1, 12, 13, tzinfo=UTC)
    shifts = (
        Shift("early", 1, start, start + timedelta(hours=4)),
        Shift("overlap", 1, start + timedelta(hours=2), start + timedelta(hours=6)),
        Shift("late", 1, start + timedelta(hours=4), start + timedelta(hours=8)),
        Shift("untimed", 1),
    )
    employee = Employee(
        "alice", frozenset(shift.id for shift in shifts), 2, {"early": 1, "late": 1}
    )
    problem = SchedulingProblem((employee,), shifts)
    result = SchedulingService(MILPSchedulingSolver()).solve(problem)
    assert result.status == ScheduleStatus.OPTIMAL
    assert result.positions_filled == 2
    assert result.coverage == 0.5
    assert {item.shift_id for item in result.employee_assignments} == {"early", "late"}


def test_preference_score_cannot_outweigh_filling_a_position() -> None:
    problem = SchedulingProblem(
        (
            Employee("alice", frozenset({"a", "b"}), preferences={"a": 1000, "b": -1000}),
            Employee("bob", frozenset({"a"})),
        ),
        (Shift("a", 1), Shift("b", 1)),
    )
    result = SchedulingService(MILPSchedulingSolver()).solve(problem)
    assert result.status == ScheduleStatus.OPTIMAL
    assert result.coverage == 1.0
    assert set(result.employee_assignments) == {
        EmployeeAssignment("alice", "b"),
        EmployeeAssignment("bob", "a"),
    }


def test_overlapping_shifts_cannot_both_be_selected_even_with_positive_scores() -> None:
    start = datetime(2026, 1, 12, 13, tzinfo=UTC)
    employee = Employee("alice", frozenset({"a", "b"}), 2, {"a": 5, "b": 9})
    problem = SchedulingProblem(
        (employee,),
        (
            Shift("a", 1, start, start + timedelta(hours=4)),
            Shift("b", 1, start + timedelta(hours=2), start + timedelta(hours=6)),
        ),
    )
    result = SchedulingService(MILPSchedulingSolver()).solve(problem)
    assert result.status == ScheduleStatus.OPTIMAL
    assert result.employee_assignments == (EmployeeAssignment("alice", "b"),)


def test_preferences_break_coverage_ties() -> None:
    problem = SchedulingProblem(
        (
            Employee("alice", frozenset({"a"}), preferences={"a": -1}),
            Employee("bob", frozenset({"a"})),
        ),
        (Shift("a", 1),),
    )
    result = SchedulingService(MILPSchedulingSolver()).solve(problem)
    assert result.status == ScheduleStatus.OPTIMAL
    assert result.employee_assignments == (EmployeeAssignment("bob", "a"),)


@pytest.mark.parametrize(
    "problem",
    [
        SchedulingProblem((), ()),
        SchedulingProblem((), (Shift("a", 2),)),
        SchedulingProblem((Employee("alice", frozenset()),), ()),
        SchedulingProblem((Employee("alice", frozenset({"a"})),), (Shift("a", 0),)),
    ],
)
def test_empty_or_unassignable_models(problem: SchedulingProblem) -> None:
    result = SchedulingService(MILPSchedulingSolver()).solve(problem)
    assert result.status == ScheduleStatus.OPTIMAL
    assert result.positions_filled == 0
    assert result.employee_assignments == ()
    assert result.total_positions == problem.total_positions
    assert result.coverage == (0.0 if problem.total_positions else 1.0)


@pytest.mark.parametrize("seconds", [0, -1, 61, float("nan"), float("inf")])
def test_invalid_solver_time_limit(seconds: float) -> None:
    with pytest.raises(ValueError, match="Time limit"):
        MILPSchedulingSolver(seconds)


def preference_problem() -> SchedulingProblem:
    return SchedulingProblem(
        (Employee("alice", frozenset({"a"}), preferences={"a": 1}),), (Shift("a", 1),)
    )


def test_primary_timeout_never_starts_preference_stage(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(
        highspy.Highs, "getModelStatus", lambda _: highspy.HighsModelStatus.kTimeLimit
    )
    result = SchedulingService(MILPSchedulingSolver()).solve(preference_problem())
    assert result.status == ScheduleStatus.FEASIBLE
    assert result.time_limit_reached
    assert result.positions_filled == 1


def test_primary_timeout_without_incumbent(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(
        highspy.Highs, "getModelStatus", lambda _: highspy.HighsModelStatus.kTimeLimit
    )
    monkeypatch.setattr(highspy.Highs, "getSolution", lambda _: highspy.HighsSolution())
    with pytest.raises(SolverFailure) as failure:
        MILPSchedulingSolver().solve(preference_problem())
    assert failure.value.status == FailureStatus.TIME_LIMIT


def test_preference_timeout_keeps_primary_incumbent(monkeypatch: pytest.MonkeyPatch) -> None:
    outcomes = iter(
        [_StageResult((EmployeeAssignment("alice", "a"),), True), _StageResult(None, False)]
    )
    monkeypatch.setattr(MILPSchedulingSolver, "_solve_stage", lambda *_: next(outcomes))
    result = SchedulingService(MILPSchedulingSolver()).solve(preference_problem())
    assert result.status == ScheduleStatus.FEASIBLE
    assert result.time_limit_reached
    assert result.employee_assignments == (EmployeeAssignment("alice", "a"),)


@pytest.mark.parametrize(
    ("native_status", "status"),
    [
        (highspy.HighsModelStatus.kInfeasible, FailureStatus.INFEASIBLE),
        (highspy.HighsModelStatus.kSolveError, FailureStatus.SOLVER_ERROR),
    ],
)
def test_unexpected_native_statuses(
    monkeypatch: pytest.MonkeyPatch, native_status: highspy.HighsModelStatus, status: FailureStatus
) -> None:
    monkeypatch.setattr(highspy.Highs, "getModelStatus", lambda _: native_status)
    with pytest.raises(SolverFailure) as failure:
        MILPSchedulingSolver().solve(preference_problem())
    assert failure.value.status == status


@pytest.mark.parametrize("seed", range(8))
def test_solvers_agree_on_optimal_matching_coverage(seed: int) -> None:
    rng = Random(seed)
    shifts = tuple(Shift(f"s{i}", rng.randint(0, 3)) for i in range(6))
    employees = tuple(
        Employee(f"e{i}", frozenset(shift.id for shift in shifts if rng.random() < 0.25))
        for i in range(10)
    )
    problem = SchedulingProblem(employees, shifts)
    flow = FlowMatchingSolver().solve(problem)
    milp = MILPSchedulingSolver().solve(problem)
    validator = ScheduleValidator()
    for schedule in (flow, milp):
        validator.validate(problem, schedule)
        assert schedule.status == ScheduleStatus.OPTIMAL
    assert flow.positions_filled == milp.positions_filled
