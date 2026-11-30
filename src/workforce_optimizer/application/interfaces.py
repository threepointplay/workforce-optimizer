from abc import ABC, abstractmethod
from enum import StrEnum
from math import isfinite

from workforce_optimizer.domain.model import Schedule, SchedulingProblem

DEFAULT_TIME_LIMIT_SECONDS = 5.0
MAX_TIME_LIMIT_SECONDS = 60.0


def validate_time_limit(seconds: float) -> None:
    if not isfinite(seconds) or not 0 < seconds <= MAX_TIME_LIMIT_SECONDS:
        raise ValueError(
            f"Time limit must be greater than zero and at most {MAX_TIME_LIMIT_SECONDS:g}"
        )


class UnsupportedConstraintsError(ValueError):
    """The selected solver cannot enforce the supplied constraints."""


class FailureStatus(StrEnum):
    INFEASIBLE = "infeasible"
    TIME_LIMIT = "time_limit"
    SOLVER_ERROR = "solver_error"


class SolverFailure(RuntimeError):
    def __init__(self, status: FailureStatus, message: str) -> None:
        super().__init__(message)
        self.status = status


class SchedulingSolver(ABC):
    """Contract shared by all workforce scheduling algorithms."""

    @abstractmethod
    def solve(self, problem: SchedulingProblem) -> Schedule:
        """Return a candidate schedule or raise a typed solver failure."""
