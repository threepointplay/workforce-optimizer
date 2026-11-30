from dataclasses import dataclass

from workforce_optimizer.application.scheduler import SolverName


@dataclass(frozen=True, slots=True)
class SolverCapabilities:
    description: str
    supported_constraints: tuple[str, ...]


SOLVER_CAPABILITIES: dict[SolverName, SolverCapabilities] = {
    "max_flow": SolverCapabilities(
        "Custom Edmonds-Karp maximum flow for capacitated bipartite matching.",
        ("availability", "staffing_capacity", "one_shift_per_employee"),
    ),
    "milp": SolverCapabilities(
        "PuLP and HiGHS mixed-integer optimization for coverage and shift preferences.",
        ("availability", "staffing_capacity", "max_shifts", "shift_intervals", "preferences"),
    ),
}
