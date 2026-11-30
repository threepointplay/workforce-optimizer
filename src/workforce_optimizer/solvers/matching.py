from time import monotonic

from workforce_optimizer.algorithms.max_flow import FlowGraph
from workforce_optimizer.application.interfaces import (
    DEFAULT_TIME_LIMIT_SECONDS,
    FailureStatus,
    SchedulingSolver,
    SolverFailure,
    UnsupportedConstraintsError,
    validate_time_limit,
)
from workforce_optimizer.domain.model import (
    EmployeeAssignment,
    Schedule,
    ScheduleStatus,
    SchedulingProblem,
)


class FlowMatchingSolver(SchedulingSolver):
    """Maximizes staffing coverage using a max-flow approach."""

    def __init__(self, time_limit: float = DEFAULT_TIME_LIMIT_SECONDS) -> None:
        validate_time_limit(time_limit)
        self._time_limit = time_limit

    def solve(self, problem: SchedulingProblem) -> Schedule:
        """Solve the problem using a max-flow approach."""
        deadline = monotonic() + self._time_limit
        employees = problem.employees
        shifts = problem.shifts
        if any(employee.max_shifts != 1 or employee.preferences for employee in employees):
            raise UnsupportedConstraintsError(
                "max_flow requires max_shifts=1 and does not support preferences"
            )
        if any(shift.start is not None for shift in shifts):
            raise UnsupportedConstraintsError("max_flow does not support shift timestamps")
        employee_count = len(employees)
        shift_count = len(shifts)

        # Map to vertex IDs.
        source = 0
        sink = employee_count + shift_count + 1
        graph = FlowGraph(sink + 1)

        employee_vertex_ids = {employee.id: i + 1 for i, employee in enumerate(employees)}

        shift_vertex_ids = {shift.id: employee_count + i + 1 for i, shift in enumerate(shifts)}

        # Map flow from source -> employees.
        # In this implementation, each employee works at most one shift.
        for employee in employees:
            graph.add_edge(source, employee_vertex_ids[employee.id], 1)

        # Then map from shifts -> sink.
        # In this implementation, each shift has its own needed capacity.
        for shift in shifts:
            graph.add_edge(shift_vertex_ids[shift.id], sink, shift.required_staff)

        # Finally map from employees -> shifts.
        # Track the original edge IDs in the form edge_id : (employee_id, shift_id)
        original_edge_ids: dict[int, tuple[str, str]] = {}
        for employee in employees:
            if monotonic() >= deadline:
                raise SolverFailure(FailureStatus.TIME_LIMIT, "Maximum-flow time limit reached")
            for shift_id in sorted(employee.available_shifts):
                edge_id = graph.add_edge(
                    employee_vertex_ids[employee.id],
                    shift_vertex_ids[shift_id],
                    1,
                )

                original_edge_ids[edge_id] = (
                    employee.id,
                    shift_id,
                )

        # Now recover the employee-shift assignments from max flow.
        try:
            flow_result = graph.max_flow(source, sink, deadline=deadline)
        except TimeoutError as exc:
            raise SolverFailure(FailureStatus.TIME_LIMIT, str(exc)) from exc

        employee_assignments = tuple(
            EmployeeAssignment(
                employee_id=employee_id,
                shift_id=shift_id,
            )
            for edge_id, (employee_id, shift_id) in original_edge_ids.items()
            if flow_result.edge_flows[edge_id] == 1
        )

        return Schedule(
            employee_assignments,
            "max_flow",
            flow_result.value,
            problem.total_positions,
            ScheduleStatus.OPTIMAL,
        )
