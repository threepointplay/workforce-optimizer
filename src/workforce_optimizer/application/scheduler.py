from typing import Literal

from workforce_optimizer.application.interfaces import SchedulingSolver
from workforce_optimizer.application.validation import ScheduleValidator
from workforce_optimizer.domain.model import Schedule, SchedulingProblem

SolverName = Literal["max_flow", "milp"]


class SchedulingService:
    def __init__(self, solver: SchedulingSolver) -> None:
        self._solver = solver
        self._validator = ScheduleValidator()

    def solve(self, problem: SchedulingProblem) -> Schedule:
        schedule = self._solver.solve(problem)
        self._validator.validate(problem, schedule)
        return schedule
