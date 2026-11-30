"""FastAPI payloads and conversion to and from scheduling domain objects."""

import re
from typing import Annotated, Literal, Self

from pydantic import AwareDatetime, BaseModel, ConfigDict, Field, field_validator

from workforce_optimizer.application.scheduler import SolverName
from workforce_optimizer.domain.model import (
    Employee,
    Schedule,
    ScheduleStatus,
    SchedulingProblem,
    Shift,
)

Identifier = Annotated[str, Field(strict=True, min_length=1, max_length=128)]
Score = Annotated[int, Field(strict=True, ge=-1000, le=1000)]
TIMESTAMP = re.compile(
    r"[0-9]{4}-[0-9]{2}-[0-9]{2}T[0-9]{2}:[0-9]{2}:[0-9]{2}(?:\.[0-9]{1,6})?(?:Z|[+-][0-9]{2}:[0-9]{2})"
)

MAX_FLOW_EXAMPLE = {
    "solver": "max_flow",
    "employees": [{"id": "alice", "available_shifts": ["opening"]}],
    "shifts": [{"id": "opening", "required_staff": 2}],
}

MILP_EXAMPLE = {
    "solver": "milp",
    "employees": [
        {"id": "alice", "available_shifts": ["opening", "closing"], "max_shifts": 2},
        {"id": "bob", "available_shifts": ["opening"], "preferences": {"opening": 3}},
    ],
    "shifts": [
        {
            "id": "opening",
            "required_staff": 1,
            "start": "2026-01-12T08:00:00-05:00",
            "end": "2026-01-12T12:00:00-05:00",
        },
        {
            "id": "closing",
            "required_staff": 1,
            "start": "2026-01-12T12:00:00-05:00",
            "end": "2026-01-12T16:00:00-05:00",
        },
    ],
}


class EmployeeRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    id: Identifier
    available_shifts: list[Identifier]
    max_shifts: int = Field(default=1, strict=True, ge=1)
    preferences: dict[Identifier, Score] = Field(default_factory=dict)


class ShiftRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    id: Identifier
    required_staff: int = Field(strict=True, ge=0)
    start: AwareDatetime | None = Field(default=None, description="RFC 3339 start, inclusive.")
    end: AwareDatetime | None = Field(default=None, description="RFC 3339 end, exclusive.")

    @field_validator("start", "end", mode="before")
    @classmethod
    def require_explicit_offset(cls, value: object) -> object:
        if value is not None and (not isinstance(value, str) or not TIMESTAMP.fullmatch(value)):
            raise ValueError("Use an RFC 3339 timestamp with seconds and an explicit offset")
        return value


class SolveRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    solver: SolverName = "max_flow"
    employees: list[EmployeeRequest]
    shifts: list[ShiftRequest]

    def to_problem(self) -> SchedulingProblem:
        return SchedulingProblem(
            employees=tuple(
                Employee(
                    item.id, frozenset(item.available_shifts), item.max_shifts, item.preferences
                )
                for item in self.employees
            ),
            shifts=tuple(
                Shift(item.id, item.required_staff, item.start, item.end) for item in self.shifts
            ),
        )


class HealthResponse(BaseModel):
    status: Literal["ok"] = "ok"


class SolverResponse(BaseModel):
    name: SolverName
    description: str
    supported_constraints: tuple[str, ...]


class AssignmentResponse(BaseModel):
    employee_id: str
    shift_id: str


class SolveResponse(BaseModel):
    model_config = ConfigDict(
        json_schema_extra={
            "examples": [
                {
                    "solver": "max_flow",
                    "status": "optimal",
                    "time_limit_reached": False,
                    "employee_assignments": [{"employee_id": "alice", "shift_id": "opening"}],
                    "positions_filled": 1,
                    "total_positions": 2,
                    "unfilled_positions": 1,
                    "coverage": 0.5,
                    "execution_time_ms": 0.18,
                }
            ]
        }
    )

    solver: SolverName
    status: ScheduleStatus
    time_limit_reached: bool
    employee_assignments: tuple[AssignmentResponse, ...]
    positions_filled: int
    total_positions: int
    unfilled_positions: int
    coverage: float
    execution_time_ms: float = Field(ge=0, description="Solver and feasibility validation time.")

    @classmethod
    def from_schedule(cls, solver: SolverName, schedule: Schedule, elapsed: float) -> Self:
        return cls(
            solver=solver,
            status=schedule.status,
            time_limit_reached=schedule.time_limit_reached,
            employee_assignments=tuple(
                AssignmentResponse(employee_id=item.employee_id, shift_id=item.shift_id)
                for item in schedule.employee_assignments
            ),
            positions_filled=schedule.positions_filled,
            total_positions=schedule.total_positions,
            unfilled_positions=schedule.unfilled_positions,
            coverage=schedule.coverage,
            execution_time_ms=elapsed * 1000,
        )


class ErrorDetail(BaseModel):
    status: str
    message: str


class ErrorResponse(BaseModel):
    detail: ErrorDetail
