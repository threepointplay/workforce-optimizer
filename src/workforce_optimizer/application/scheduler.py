from workforce_optimizer.domain.model import Schedule, SchedulingProblem
from workforce_optimizer.solvers.matching import SchedulingSolver


class SchedulingService: 
    def __init__(self, solver: SchedulingSolver) -> None: 
        self._solver = solver 

    def solve(self, problem: SchedulingProblem) -> Schedule: 
        return self._solver.solve(problem)
