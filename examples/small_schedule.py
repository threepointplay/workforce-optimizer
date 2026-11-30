"""Solve the weekend clinic dataset directly, without starting an HTTP server."""

from pathlib import Path
from time import perf_counter

from workforce_optimizer.application.scheduler import SchedulingService
from workforce_optimizer.schemas import SolveRequest, SolveResponse
from workforce_optimizer.solvers.milp import MILPSchedulingSolver


def main() -> None:
    dataset = Path(__file__).with_name("clinic_schedule.json")
    request = SolveRequest.model_validate_json(dataset.read_bytes())
    problem = request.to_problem()
    start = perf_counter()
    schedule = SchedulingService(MILPSchedulingSolver()).solve(problem)
    response = SolveResponse.from_schedule(request.solver, schedule, perf_counter() - start)
    print(response.model_dump_json(indent=2))


if __name__ == "__main__":
    main()
