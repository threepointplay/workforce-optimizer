"""Compare solve times on identical matching instances and run a separate MILP example."""

import argparse
import csv
import platform
import sys
from importlib.metadata import version
from io import StringIO
from pathlib import Path
from random import Random
from statistics import median
from time import perf_counter

from workforce_optimizer.application.interfaces import SchedulingSolver
from workforce_optimizer.application.validation import ScheduleValidator
from workforce_optimizer.domain.model import (
    Employee,
    Schedule,
    ScheduleStatus,
    SchedulingProblem,
    Shift,
)
from workforce_optimizer.schemas import SolveRequest
from workforce_optimizer.solvers.matching import FlowMatchingSolver
from workforce_optimizer.solvers.milp import MILPSchedulingSolver

CASES = (
    (40, 12, 0.20),
    (100, 30, 0.15),
    (200, 60, 0.25),
)
SEED = 2026


def matching_problem(
    employees: int, shifts: int, probability: float, seed: int
) -> SchedulingProblem:
    rng = Random(seed)
    shift_rows = tuple(Shift(f"s{i}", 4) for i in range(shifts))
    return SchedulingProblem(
        tuple(
            Employee(
                f"e{i}", frozenset(shift.id for shift in shift_rows if rng.random() < probability)
            )
            for i in range(employees)
        ),
        shift_rows,
    )


def measure(
    solver: SchedulingSolver, problem: SchedulingProblem, repetitions: int
) -> tuple[Schedule, float]:
    validator = ScheduleValidator()
    validator.validate(problem, solver.solve(problem))  # Warm up each solver and instance.
    times = []
    for _ in range(repetitions):
        start = perf_counter()
        schedule = solver.solve(problem)
        times.append((perf_counter() - start) * 1000)
        validator.validate(problem, schedule)
        if schedule.status != ScheduleStatus.OPTIMAL:
            raise RuntimeError(f"{schedule.algorithm} did not prove optimality")
    return schedule, median(times)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--repeats", default=5, type=int, help="Measured runs per solver and instance"
    )
    parser.add_argument(
        "--output", type=Path, default=Path("benchmark-results.csv"), help="CSV output path"
    )
    args = parser.parse_args()
    if args.repeats < 1:
        parser.error("--repeats must be positive")

    print(
        f"{platform.platform()}, {platform.processor()}, Python {platform.python_version()}, "
        f"PuLP {version('pulp')}, highspy {version('highspy')}; seed={SEED}, repeats={args.repeats}",
        file=sys.stderr,
    )
    csv_buffer = StringIO()
    output = csv.writer(csv_buffer, lineterminator="\n")
    output.writerow(
        (
            "case",
            "employees",
            "shifts",
            "eligible_pairs",
            "density",
            "solver",
            "filled",
            "demand",
            "status",
            "median_solve_ms",
        )
    )

    flow, milp = FlowMatchingSolver(), MILPSchedulingSolver()
    cases: list[tuple[str, SchedulingProblem, tuple[SchedulingSolver, ...]]] = [
        (f"matching_{i}", matching_problem(*config, seed=SEED + i), (flow, milp))
        for i, config in enumerate(CASES, start=1)
    ]
    clinic_path = Path(__file__).resolve().parents[1] / "examples" / "clinic_schedule.json"
    clinic = SolveRequest.model_validate_json(clinic_path.read_bytes()).to_problem()
    cases.append(("clinic", clinic, (milp,)))

    for label, problem, solvers in cases:
        employees, shifts = len(problem.employees), len(problem.shifts)
        pairs = sum(len(employee.available_shifts) for employee in problem.employees)
        results = [measure(solver, problem, args.repeats) for solver in solvers]
        if len({schedule.positions_filled for schedule, _ in results}) != 1:
            raise RuntimeError(f"Optimal coverage differs for {label}")
        for schedule, elapsed in results:
            output.writerow(
                (
                    label,
                    employees,
                    shifts,
                    pairs,
                    f"{pairs / (employees * shifts):.3f}",
                    schedule.algorithm,
                    schedule.positions_filled,
                    schedule.total_positions,
                    schedule.status,
                    f"{elapsed:.3f}",
                )
            )

    args.output.write_text(csv_buffer.getvalue(), encoding="utf-8")
    print(f"Wrote {args.output}")


if __name__ == "__main__":
    main()
