"""Stateless HTTP interface for the scheduling service."""

import logging
from collections.abc import Mapping
from dataclasses import dataclass
from os import getenv
from threading import BoundedSemaphore
from time import perf_counter
from typing import Annotated, Self

from fastapi import Body, FastAPI, HTTPException

from workforce_optimizer.application.interfaces import (
    DEFAULT_TIME_LIMIT_SECONDS,
    FailureStatus,
    SchedulingSolver,
    SolverFailure,
    UnsupportedConstraintsError,
    validate_time_limit,
)
from workforce_optimizer.application.scheduler import SchedulingService, SolverName
from workforce_optimizer.application.solver_catalog import SOLVER_CAPABILITIES
from workforce_optimizer.domain.model import InvalidProblemError
from workforce_optimizer.schemas import (
    MAX_FLOW_EXAMPLE,
    MILP_EXAMPLE,
    ErrorDetail,
    ErrorResponse,
    HealthResponse,
    SolveRequest,
    SolveResponse,
    SolverResponse,
)
from workforce_optimizer.solvers.matching import FlowMatchingSolver
from workforce_optimizer.solvers.milp import MILPSchedulingSolver

logger = logging.getLogger(__name__)


@dataclass(frozen=True, slots=True)
class ApiLimits:
    max_employees: int = 200
    max_shifts: int = 100
    max_eligible_pairs: int = 5000
    time_limit_seconds: float = DEFAULT_TIME_LIMIT_SECONDS
    max_concurrent_solves: int = 2

    def __post_init__(self) -> None:
        if (
            min(
                self.max_employees,
                self.max_shifts,
                self.max_eligible_pairs,
                self.max_concurrent_solves,
            )
            < 1
        ):
            raise ValueError("API size and concurrency limits must be positive")
        validate_time_limit(self.time_limit_seconds)

    @classmethod
    def from_environment(cls) -> Self:
        defaults = cls()
        return cls(
            max_employees=int(getenv("WORKFORCE_MAX_EMPLOYEES", str(defaults.max_employees))),
            max_shifts=int(getenv("WORKFORCE_MAX_SHIFTS", str(defaults.max_shifts))),
            max_eligible_pairs=int(
                getenv("WORKFORCE_MAX_ELIGIBLE_PAIRS", str(defaults.max_eligible_pairs))
            ),
            time_limit_seconds=float(
                getenv("WORKFORCE_TIME_LIMIT_SECONDS", str(defaults.time_limit_seconds))
            ),
            max_concurrent_solves=int(
                getenv("WORKFORCE_MAX_CONCURRENT_SOLVES", str(defaults.max_concurrent_solves))
            ),
        )

    def check_problem_size(self, request: SolveRequest) -> None:
        if len(request.employees) > self.max_employees:
            raise _error(
                413, "problem_too_large", f"At most {self.max_employees} employees are allowed"
            )
        if len(request.shifts) > self.max_shifts:
            raise _error(413, "problem_too_large", f"At most {self.max_shifts} shifts are allowed")
        if sum(len(item.available_shifts) for item in request.employees) > self.max_eligible_pairs:
            raise _error(
                413,
                "problem_too_large",
                f"At most {self.max_eligible_pairs} availability entries are allowed",
            )


def _error(code: int, status: str, message: str) -> HTTPException:
    return HTTPException(code, detail=ErrorDetail(status=status, message=message).model_dump())


def create_app(
    limits: ApiLimits | None = None, *, solvers: Mapping[SolverName, SchedulingSolver] | None = None
) -> FastAPI:
    limits = limits or ApiLimits.from_environment()
    implementations: dict[SolverName, SchedulingSolver] = {
        "max_flow": FlowMatchingSolver(limits.time_limit_seconds),
        "milp": MILPSchedulingSolver(limits.time_limit_seconds),
    }
    if solvers:
        implementations.update(solvers)
    services = {name: SchedulingService(solver) for name, solver in implementations.items()}
    solve_slots = BoundedSemaphore(limits.max_concurrent_solves)

    app = FastAPI(
        title="Workforce Optimizer",
        version="1.0.0",
        description="Solve workforce scheduling problems with maximum flow or mixed-integer optimization.",
    )

    @app.get("/health")
    def health() -> HealthResponse:
        return HealthResponse()

    @app.get("/api/v1/solvers")
    def list_solvers() -> list[SolverResponse]:
        return [
            SolverResponse(
                name=name,
                description=capabilities.description,
                supported_constraints=capabilities.supported_constraints,
            )
            for name, capabilities in SOLVER_CAPABILITIES.items()
        ]

    @app.post(
        "/api/v1/schedules/solve",
        responses={
            413: {"model": ErrorResponse, "description": "Problem size limit exceeded"},
            500: {
                "model": ErrorResponse,
                "description": "Solver or feasibility validation failure",
            },
            503: {
                "model": ErrorResponse,
                "description": "All solve slots busy or time limit reached",
            },
        },
    )
    def solve(
        request: Annotated[
            SolveRequest,
            Body(
                openapi_examples={
                    "max_flow": {"summary": "One shift per employee", "value": MAX_FLOW_EXAMPLE},
                    "milp": {"summary": "Timed shifts and preferences", "value": MILP_EXAMPLE},
                }
            ),
        ],
    ) -> SolveResponse:
        limits.check_problem_size(request)
        try:
            problem = request.to_problem()
        except InvalidProblemError as exc:
            raise HTTPException(
                422, detail=[{"loc": ["body"], "msg": str(exc), "type": "invalid_problem"}]
            ) from exc

        if not solve_slots.acquire(blocking=False):
            raise _error(503, "busy", "All optimization slots are in use")
        try:
            started = perf_counter()
            schedule = services[request.solver].solve(problem)
            return SolveResponse.from_schedule(request.solver, schedule, perf_counter() - started)
        except UnsupportedConstraintsError as exc:
            raise HTTPException(
                422,
                detail=[
                    {"loc": ["body", "solver"], "msg": str(exc), "type": "unsupported_constraints"}
                ],
            ) from exc
        except SolverFailure as exc:
            if exc.status == FailureStatus.TIME_LIMIT:
                raise _error(
                    503, exc.status, "Optimization timed out without a verified schedule"
                ) from exc
            if exc.status == FailureStatus.INFEASIBLE:
                logger.exception(
                    "Solver reported infeasibility for a model that permits empty schedules"
                )
                raise _error(500, exc.status, "Solver reported an infeasible model") from exc
            logger.exception("Scheduling solver failed")
            raise _error(500, exc.status, "Scheduling solver failed") from exc
        except Exception as exc:
            logger.exception("Scheduling failed")
            raise _error(500, FailureStatus.SOLVER_ERROR, "Scheduling solver failed") from exc
        finally:
            solve_slots.release()

    return app


app = create_app()
