from concurrent.futures import ThreadPoolExecutor
from threading import Event

import pytest
from fastapi.testclient import TestClient

from workforce_optimizer.application.api import ApiLimits, app, create_app
from workforce_optimizer.application.interfaces import (
    FailureStatus,
    SchedulingSolver,
    SolverFailure,
)
from workforce_optimizer.domain.model import (
    EmployeeAssignment,
    Schedule,
    ScheduleStatus,
    SchedulingProblem,
)
from workforce_optimizer.schemas import MAX_FLOW_EXAMPLE, MILP_EXAMPLE
from workforce_optimizer.solvers.matching import FlowMatchingSolver

PATH = "/api/v1/schedules/solve"


@pytest.fixture
def client() -> TestClient:
    return TestClient(app)


def test_health_and_solver_discovery(client: TestClient) -> None:
    assert client.get("/health").json() == {"status": "ok"}
    response = client.get("/api/v1/solvers")
    assert response.status_code == 200
    solvers = {item["name"]: item for item in response.json()}
    assert set(solvers) == {"max_flow", "milp"}
    assert "one_shift_per_employee" in solvers["max_flow"]["supported_constraints"]
    assert "shift_intervals" in solvers["milp"]["supported_constraints"]


def test_max_flow_response(client: TestClient) -> None:
    response = client.post(PATH, json=MAX_FLOW_EXAMPLE)
    assert response.status_code == 200
    body = response.json()
    assert body.pop("execution_time_ms") >= 0.0
    assert body == {
        "solver": "max_flow",
        "status": "optimal",
        "time_limit_reached": False,
        "employee_assignments": [{"employee_id": "alice", "shift_id": "opening"}],
        "positions_filled": 1,
        "total_positions": 2,
        "unfilled_positions": 1,
        "coverage": 0.5,
    }


def test_milp_response(client: TestClient) -> None:
    response = client.post(PATH, json=MILP_EXAMPLE)
    assert response.status_code == 200
    body = response.json()
    assert body["solver"] == "milp"
    assert body["status"] == "optimal"
    assert body["positions_filled"] == 2
    assert body["coverage"] == 1.0
    assert {tuple(sorted(item.items())) for item in body["employee_assignments"]} == {
        (("employee_id", "alice"), ("shift_id", "closing")),
        (("employee_id", "bob"), ("shift_id", "opening")),
    }


def test_feasible_incumbent_is_serialized_without_an_optimal_status() -> None:
    class TimeLimitedSolver(SchedulingSolver):
        def solve(self, problem: SchedulingProblem) -> Schedule:
            return Schedule(
                (EmployeeAssignment("alice", "opening"),),
                "milp",
                1,
                problem.total_positions,
                ScheduleStatus.FEASIBLE,
                time_limit_reached=True,
            )

    client = TestClient(create_app(solvers={"milp": TimeLimitedSolver()}))
    response = client.post(PATH, json=MILP_EXAMPLE)
    assert response.status_code == 200
    assert response.json()["status"] == "feasible"
    assert response.json()["time_limit_reached"] is True
    assert response.json()["positions_filled"] == 1


@pytest.mark.parametrize(
    "payload",
    [
        {**MAX_FLOW_EXAMPLE, "solver": "missing"},
        {**MAX_FLOW_EXAMPLE, "shifts": [{"id": "opening", "required_staff": True}]},
        {**MAX_FLOW_EXAMPLE, "shifts": [{"id": "opening", "required_staff": -1}]},
        {**MAX_FLOW_EXAMPLE, "shifts": [{"id": "other", "required_staff": 2}]},
        {**MAX_FLOW_EXAMPLE, "employees": [{"id": " ", "available_shifts": []}]},
        {**MAX_FLOW_EXAMPLE, "employees": [{"id": "e", "available_shifts": [], "max_shifts": 0}]},
        {
            **MAX_FLOW_EXAMPLE,
            "employees": [{"id": "e", "available_shifts": [], "preferences": {"opening": 2}}],
        },
        {**MILP_EXAMPLE, "shifts": [{"id": "opening", "required_staff": 1, "start": 1700000000}]},
        {
            **MILP_EXAMPLE,
            "shifts": [{"id": "opening", "required_staff": 1, "start": "2026-01-12T08:00:00"}],
        },
        {
            **MILP_EXAMPLE,
            "shifts": [{"id": "opening", "required_staff": 1, "start": "2026-01-12T08:00:00Z"}],
        },
    ],
)
def test_invalid_inputs_return_422(client: TestClient, payload: dict[str, object]) -> None:
    response = client.post(PATH, json=payload)
    assert response.status_code == 422
    assert response.json()["detail"][0]["msg"]


@pytest.mark.parametrize(
    "payload",
    [
        {**MAX_FLOW_EXAMPLE, "employees": [{"id": "e", "available_shifts": [], "max_shifts": 2}]},
        {
            **MAX_FLOW_EXAMPLE,
            "employees": [
                {"id": "e", "available_shifts": ["opening"], "preferences": {"opening": 1}}
            ],
        },
        {
            **MAX_FLOW_EXAMPLE,
            "shifts": [
                {
                    "id": "opening",
                    "required_staff": 1,
                    "start": "2026-01-12T08:00:00Z",
                    "end": "2026-01-12T12:00:00Z",
                }
            ],
        },
    ],
)
def test_unsupported_constraints_are_rejected(
    client: TestClient, payload: dict[str, object]
) -> None:
    response = client.post(PATH, json=payload)
    assert response.status_code == 422
    assert response.json()["detail"][0]["type"] == "unsupported_constraints"


@pytest.mark.parametrize(
    ("limits", "payload"),
    [
        (ApiLimits(max_employees=1), MILP_EXAMPLE),
        (ApiLimits(max_shifts=1), MILP_EXAMPLE),
        (ApiLimits(max_eligible_pairs=1), MILP_EXAMPLE),
    ],
)
def test_model_size_limits(limits: ApiLimits, payload: dict[str, object]) -> None:
    response = TestClient(create_app(limits)).post(PATH, json=payload)
    assert response.status_code == 413
    assert response.json()["detail"]["status"] == "problem_too_large"


@pytest.mark.parametrize(
    ("status", "http_status"),
    [
        (FailureStatus.TIME_LIMIT, 503),
        (FailureStatus.INFEASIBLE, 500),
        (FailureStatus.SOLVER_ERROR, 500),
    ],
)
def test_solver_failure_mapping(status: FailureStatus, http_status: int) -> None:
    class FailingSolver(SchedulingSolver):
        def solve(self, problem: SchedulingProblem) -> Schedule:
            raise SolverFailure(status, "internal detail")

    client = TestClient(create_app(solvers={"max_flow": FailingSolver()}))
    response = client.post(PATH, json=MAX_FLOW_EXAMPLE)
    assert response.status_code == http_status
    assert response.json()["detail"]["status"] == status
    assert "internal detail" not in response.text


def test_invalid_solver_output_returns_an_internal_error() -> None:
    class BrokenSolver(SchedulingSolver):
        def solve(self, problem: SchedulingProblem) -> Schedule:
            return Schedule((), "max_flow", 1, problem.total_positions, ScheduleStatus.OPTIMAL)

    client = TestClient(create_app(solvers={"max_flow": BrokenSolver()}))
    response = client.post(PATH, json=MAX_FLOW_EXAMPLE)
    assert response.status_code == 500
    assert response.json()["detail"]["status"] == "solver_error"


def test_overlapping_requests_are_rejected_and_slot_is_released() -> None:
    entered, release = Event(), Event()

    class BlockingSolver(FlowMatchingSolver):
        def solve(self, problem: SchedulingProblem) -> Schedule:
            entered.set()
            assert release.wait(timeout=5)
            return super().solve(problem)

    app = create_app(ApiLimits(max_concurrent_solves=1), solvers={"max_flow": BlockingSolver()})

    def post() -> int:
        with TestClient(app) as client:
            return client.post(PATH, json=MAX_FLOW_EXAMPLE).status_code

    with ThreadPoolExecutor(max_workers=1) as executor:
        first = executor.submit(post)
        try:
            assert entered.wait(timeout=5)
            assert post() == 503
        finally:
            release.set()
        assert first.result(timeout=5) == 200
    assert post() == 200


def test_openapi_exposes_both_request_examples(client: TestClient) -> None:
    openapi = client.get("/openapi.json").json()
    post = openapi["paths"][PATH]["post"]
    assert set(post["requestBody"]["content"]["application/json"]["examples"]) == {
        "max_flow",
        "milp",
    }
    assert set(post["responses"]) == {"200", "413", "422", "500", "503"}
