from collections import defaultdict
from dataclasses import dataclass
from datetime import datetime
from math import isclose
from time import monotonic

import highspy
import pulp

from workforce_optimizer.application.interfaces import (
    DEFAULT_TIME_LIMIT_SECONDS,
    FailureStatus,
    SchedulingSolver,
    SolverFailure,
    validate_time_limit,
)
from workforce_optimizer.domain.model import (
    EmployeeAssignment,
    Schedule,
    ScheduleStatus,
    SchedulingProblem,
)

INTEGRALITY_TOLERANCE = 1e-6


@dataclass(frozen=True, slots=True)
class _StageResult:
    # None means HiGHS did not return an incumbent. An empty tuple is a valid solution.
    assignments: tuple[EmployeeAssignment, ...] | None
    optimal: bool


class MILPSchedulingSolver(SchedulingSolver):
    """Maximize coverage, then preference score at the proven coverage optimum."""

    def __init__(self, time_limit: float = DEFAULT_TIME_LIMIT_SECONDS) -> None:
        validate_time_limit(time_limit)
        self._time_limit = time_limit

    def solve(self, problem: SchedulingProblem) -> Schedule:
        deadline = monotonic() + self._time_limit
        shifts = {shift.id: shift for shift in problem.shifts if shift.required_staff}
        model = pulp.LpProblem("workforce_schedule", pulp.LpMaximize)
        variables: dict[EmployeeAssignment, pulp.LpVariable] = {}
        scores: dict[EmployeeAssignment, int] = {}
        shift_variables: defaultdict[str, list[pulp.LpVariable]] = defaultdict(list)

        for employee in problem.employees:
            if monotonic() >= deadline:
                raise SolverFailure(
                    FailureStatus.TIME_LIMIT, "MILP model-building time limit reached"
                )
            employee_variables: list[pulp.LpVariable] = []
            intervals: list[tuple[datetime, datetime, str, pulp.LpVariable]] = []
            for shift_id in sorted(employee.available_shifts.intersection(shifts)):
                shift = shifts[shift_id]
                assignment = EmployeeAssignment(employee.id, shift_id)
                variable = model.add_variable(f"x_{len(variables)}", cat=pulp.LpBinary)
                variables[assignment] = variable
                employee_variables.append(variable)
                shift_variables[shift_id].append(variable)
                if score := employee.preferences.get(shift_id, 0):
                    scores[assignment] = score
                if shift.start is not None and shift.end is not None:
                    intervals.append((shift.start, shift.end, shift_id, variable))

            if employee.max_shifts < len(employee_variables):
                model += pulp.lpSum(employee_variables) <= employee.max_shifts
            if employee.max_shifts > 1:
                active: list[tuple[datetime, pulp.LpVariable]] = []
                for start, end, _, variable in sorted(intervals):
                    # Half-open intervals ending at start have already released the employee.
                    active = [(upper, item) for upper, item in active if upper > start]
                    active.append((end, variable))
                    if len(active) > 1:
                        model += pulp.lpSum(item for _, item in active) <= 1

        for shift_id, eligible in shift_variables.items():
            if shifts[shift_id].required_staff < len(eligible):
                model += pulp.lpSum(eligible) <= shifts[shift_id].required_staff

        if not variables:
            return Schedule((), "milp", 0, problem.total_positions, ScheduleStatus.OPTIMAL)

        coverage = pulp.lpSum(variables.values())
        model.setObjective(coverage)
        primary = self._solve_stage(model, variables, deadline)
        if primary.assignments is None:
            raise SolverFailure(FailureStatus.TIME_LIMIT, "MILP timed out without an incumbent")

        assignments = primary.assignments
        optimal = primary.optimal
        if optimal and scores and assignments:
            fixed_coverage = len(assignments)
            model += coverage == fixed_coverage
            model.setObjective(
                pulp.lpSum(score * variables[pair] for pair, score in scores.items())
            )
            secondary = self._solve_stage(model, variables, deadline)
            optimal = secondary.optimal
            if secondary.assignments is not None:
                if len(secondary.assignments) != fixed_coverage:
                    raise SolverFailure(FailureStatus.SOLVER_ERROR, "MILP violated fixed coverage")
                primary_score = sum(scores.get(pair, 0) for pair in assignments)
                secondary_score = sum(scores.get(pair, 0) for pair in secondary.assignments)
                if secondary_score >= primary_score:
                    assignments = secondary.assignments
                elif optimal:
                    raise SolverFailure(
                        FailureStatus.SOLVER_ERROR, "MILP preference optimum regressed"
                    )

        return Schedule(
            assignments,
            "milp",
            len(assignments),
            problem.total_positions,
            ScheduleStatus.OPTIMAL if optimal else ScheduleStatus.FEASIBLE,
            time_limit_reached=not optimal,
        )

    @staticmethod
    def _solve_stage(
        model: pulp.LpProblem,
        variables: dict[EmployeeAssignment, pulp.LpVariable],
        deadline: float,
    ) -> _StageResult:
        if monotonic() >= deadline:
            return _StageResult(None, False)

        adapter = pulp.HiGHS(
            msg=False,
            threads=1,
            gapRel=0.0,
            gapAbs=0.0,
            mip_feasibility_tolerance=INTEGRALITY_TOLERANCE,
        )
        adapter.createAndConfigureSolver(model)
        adapter.buildSolverModel(model)
        solver: highspy.Highs = model.solverModel
        remaining = deadline - monotonic()
        if remaining <= 0:
            return _StageResult(None, False)
        if (
            solver.setOptionValue("time_limit", remaining) != highspy.HighsStatus.kOk
            or solver.run() == highspy.HighsStatus.kError
        ):
            raise SolverFailure(FailureStatus.SOLVER_ERROR, "HiGHS failed to solve the model")

        # PuLP's status conversion can label a time-limited run as 'optimal'.
        status = solver.getModelStatus()
        if status == highspy.HighsModelStatus.kInfeasible:
            raise SolverFailure(FailureStatus.INFEASIBLE, "HiGHS reported an infeasible model")
        optimal = status == highspy.HighsModelStatus.kOptimal
        if not optimal and status != highspy.HighsModelStatus.kTimeLimit:
            raise SolverFailure(
                FailureStatus.SOLVER_ERROR, f"Unexpected HiGHS termination: {status.name}"
            )

        solution = solver.getSolution()
        feasible = (
            solution.value_valid
            and solver.getInfo().primal_solution_status
            == highspy.SolutionStatus.kSolutionStatusFeasible.value
        )
        if not feasible:
            if optimal:
                raise SolverFailure(
                    FailureStatus.SOLVER_ERROR, "HiGHS optimum has no valid solution"
                )
            return _StageResult(None, False)

        selected = set()
        for variable, value in zip(model.variables(), solution.col_value, strict=True):
            if isclose(value, 1.0, abs_tol=INTEGRALITY_TOLERANCE):
                selected.add(variable)
            elif not isclose(value, 0.0, abs_tol=INTEGRALITY_TOLERANCE):
                raise SolverFailure(FailureStatus.SOLVER_ERROR, "HiGHS returned a nonbinary value")
        return _StageResult(
            tuple(pair for pair, variable in variables.items() if variable in selected),
            optimal,
        )
