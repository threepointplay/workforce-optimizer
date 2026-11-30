import pytest

from workforce_optimizer.application.interfaces import FailureStatus, SolverFailure
from workforce_optimizer.application.scheduler import SchedulingService
from workforce_optimizer.domain.model import (
    Employee,
    ScheduleStatus,
    SchedulingProblem,
    Shift,
)
from workforce_optimizer.solvers.matching import (
    FlowMatchingSolver,
)


def test_full_coverage() -> None:
    problem = SchedulingProblem(
        employees=(
            Employee("alice", frozenset({"mon", "tue"})),
            Employee("bob", frozenset({"mon"})),
            Employee("charlie", frozenset({"tue"})),
        ),
        shifts=(
            Shift("mon", 1),
            Shift("tue", 1),
        ),
    )

    result = FlowMatchingSolver().solve(problem)

    assert result.positions_filled == 2
    assert result.total_positions == 2
    assert result.coverage == 1.0
    assert len(result.employee_assignments) == 2

    employee_ids = [assignment.employee_id for assignment in result.employee_assignments]

    shift_ids = [assignment.shift_id for assignment in result.employee_assignments]

    assert len(employee_ids) == len(set(employee_ids))
    assert set(shift_ids) == {"mon", "tue"}


def test_insufficient_employees() -> None:
    problem = SchedulingProblem(
        employees=(Employee("alice", frozenset({"mon"})),),
        shifts=(Shift("mon", 3),),
    )

    result = FlowMatchingSolver().solve(problem)

    assert result.positions_filled == 1
    assert result.total_positions == 3
    assert result.coverage == 1 / 3


def test_empty_problem() -> None:
    problem = SchedulingProblem(
        employees=(),
        shifts=(),
    )

    result = FlowMatchingSolver().solve(problem)

    assert result.positions_filled == 0
    assert result.employee_assignments == ()
    assert result.coverage == 1.0


def test_matching_only_uses_available_positions() -> None:
    problem = SchedulingProblem(
        (Employee("alice", frozenset({"closed"})), Employee("bob", frozenset())),
        (Shift("closed", 0), Shift("open", 3)),
    )
    result = SchedulingService(FlowMatchingSolver()).solve(problem)
    assert result.employee_assignments == ()
    assert result.unfilled_positions == 3
    assert result.status == ScheduleStatus.OPTIMAL


def test_flow_respects_solve_deadline(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr("workforce_optimizer.algorithms.max_flow.monotonic", lambda: float("inf"))
    with pytest.raises(SolverFailure) as failure:
        FlowMatchingSolver().solve(SchedulingProblem((), ()))
    assert failure.value.status == FailureStatus.TIME_LIMIT
