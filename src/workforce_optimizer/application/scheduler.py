from workforce_optimizer.solvers.matching import SchedulingSolver 
from workforce_optimizer.domain.model import SchedulingProblem, Schedule 

class SchedulingService: 
    def __init__(self, solver: SchedulingSolver) -> None: 
        self._solver = solver 

    def solve(self, problem: SchedulingProblem) -> Schedule: 
        return self._solver.solve(problem)
