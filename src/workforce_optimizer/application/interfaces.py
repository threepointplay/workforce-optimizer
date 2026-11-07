from abc import ABC, abstractmethod
from workforce_optimizer.domain.model import SchedulingProblem, Schedule 


class SchedulingSolver():
    """
    Interface for all workforce scheduling algorithms.
    """

    @abstractmethod
    def solve(self, problem: SchedulingProblem) -> Schedule: 
        """Return an optimal schedule for the given problem."""
        ...

     

    

