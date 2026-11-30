from abc import abstractmethod

from workforce_optimizer.domain.model import Schedule, SchedulingProblem


class SchedulingSolver:
    """
    Interface for all workforce scheduling algorithms.
    """

    @abstractmethod
    def solve(self, problem: SchedulingProblem) -> Schedule: 
        """Return an optimal schedule for the given problem."""
        ...

     

    

