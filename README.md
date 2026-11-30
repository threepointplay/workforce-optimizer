# Workforce Optimizer

**Better shift coverage. Fewer scheduling conflicts. Two ways to find the best assignment.**

Workforce Optimizer is a Python scheduling engine that turns employee availability and staffing requirements into actionable shift assignments. It tackles the same operational goal with two complementary approaches: a **from-scratch Edmonds–Karp max-flow solver** for matching and a **mixed-integer linear programming (MILP) solver** for richer scheduling constraints. A typed **FastAPI** service exposes the solvers through a consistent interface, and independent validation checks the schedules they produce.

**Built with:** Python · Edmonds–Karp · PuLP / HiGHS · FastAPI · Pydantic · pytest

## What it does

- **Maximizes coverage:** fills as many requested staffing positions as the available employees and constraints permit.
- **Handles real scheduling constraints:** the MILP model supports multiple shifts per employee, overlapping-shift restrictions, and assignment preferences.
- **Uses the right solver for the problem:** custom network flow for one-shift matching, MILP for more expressive scheduling.
- **Separates optimization from application logic:** solvers share a service interface; the API does not need to know how a schedule was computed.
- **Verifies results independently:** assignment feasibility and reported staffing metrics are checked outside the solvers.
- **Offers a practical interface:** documented HTTP endpoints, solver discovery, configurable problem limits, and bounded execution.

## How it works

```mermaid
flowchart TB
    C[API client] --> A[FastAPI]
    A --> S[Scheduling service]
    S --> D{Selected solver}
    D --> F[Max-flow matching]
    D --> M[MILP scheduling]
    F --> E[Custom Edmonds–Karp]
    M --> H[PuLP + HiGHS]
    E --> V[Independent schedule validation]
    H --> V
    V --> R[Assignments, coverage and solver status]
    R --> A
```

| Solver | Use it for | Objective |
| --- | --- | --- |
| `max_flow` | At most one shift per employee, availability, and shift capacity | Maximize filled positions |
| `milp` | The same constraints plus per-employee shift limits, overlapping shift times, and preferences | Maximize filled positions, then maximize preference score at that coverage |

## Quickstart

From a fresh checkout with Python 3.12 or newer:

```bash
python -m venv .venv
source .venv/bin/activate
python -m pip install ".[dev]"
python -m uvicorn workforce_optimizer.application.api:app
```

On PowerShell, activate with `.venv\Scripts\Activate.ps1` or use `.venv\Scripts\python.exe` in place of `python` after creating the environment. Installing `.[dev]` adds the quality checks. Installing `.` is sufficient for the API. The `highspy` package provides the in-process HiGHS backend.

Open [Swagger UI](http://127.0.0.1:8000/docs) to try either solver. Submit the included [matching example](examples/matching_schedule.json) and [clinic dataset](examples/clinic_schedule.json) from the repository root:

```bash
curl -H "Content-Type: application/json" --data-binary "@examples/matching_schedule.json" http://127.0.0.1:8000/api/v1/schedules/solve
curl -H "Content-Type: application/json" --data-binary "@examples/clinic_schedule.json" http://127.0.0.1:8000/api/v1/schedules/solve
```

Use `curl.exe` on PowerShell. To run the clinic example directly in Python, use `python examples/small_schedule.py`. It models a fictional weekend clinic with overlapping reception, triage, and walk-in shifts, a two-shift limit per person, and different shift preferences.

## API

| Method and route | Description |
| --- | --- |
| `GET /health` | Returns `{"status":"ok"}` |
| `GET /api/v1/solvers` | Lists solver names, descriptions, and supported constraints |
| `POST /api/v1/schedules/solve` | Solves a problem and returns assignments, staffing metrics, solver status, and elapsed time |
| `GET /openapi.json` | Returns the OpenAPI document |

### Max-flow request

```json
{
  "solver": "max_flow",
  "employees": [{"id": "alice", "available_shifts": ["opening"]}],
  "shifts": [{"id": "opening", "required_staff": 2}]
}
```

```json
{
  "solver": "max_flow",
  "status": "optimal",
  "time_limit_reached": false,
  "employee_assignments": [{"employee_id": "alice", "shift_id": "opening"}],
  "positions_filled": 1,
  "total_positions": 2,
  "unfilled_positions": 1,
  "coverage": 0.5,
  "execution_time_ms": 0.327
}
```

### MILP request

```json
{
  "solver": "milp",
  "employees": [
    {"id": "alice", "available_shifts": ["opening", "closing"], "max_shifts": 2},
    {"id": "bob", "available_shifts": ["opening"], "preferences": {"opening": 3}}
  ],
  "shifts": [
    {"id": "opening", "required_staff": 1, "start": "2026-01-12T08:00:00-05:00", "end": "2026-01-12T12:00:00-05:00"},
    {"id": "closing", "required_staff": 1, "start": "2026-01-12T12:00:00-05:00", "end": "2026-01-12T16:00:00-05:00"}
  ]
}
```

```json
{
  "solver": "milp",
  "status": "optimal",
  "time_limit_reached": false,
  "employee_assignments": [
    {"employee_id": "alice", "shift_id": "closing"},
    {"employee_id": "bob", "shift_id": "opening"}
  ],
  "positions_filled": 2,
  "total_positions": 2,
  "unfilled_positions": 0,
  "coverage": 1.0,
  "execution_time_ms": 22.663
}
```

The default solver is `max_flow`, and `max_shifts` defaults to 1 for each employee. IDs are nonblank strings of up to 128 characters and unique within each collection. Staffing requirements are nonnegative integers. Preference scores are integers from -1000 to 1000 keyed by available shift ID, with missing scores treated as zero. Coverage is filled positions divided by demanded positions, or 1.0 when demand is zero. Empty employee and shift lists are valid when availability references resolve.

Timed shifts require both timestamps in RFC 3339 form with seconds and an explicit offset or `Z`. Fractional seconds can have up to six digits. Times are normalized to UTC. Intervals are half-open `[start, end)`, so shifts that touch can be worked consecutively. Untimed shifts participate in coverage and assignment limits and have no overlap constraints. Use MILP when specifying timestamps, preferences, or assignment limits above 1.

| HTTP status | Meaning |
| --- | --- |
| `200` | A validated schedule. `optimal` indicates the objectives were proven. `feasible` indicates a time limit interrupted proof and a validated candidate was available. |
| `413` | The problem exceeds a configured size limit. |
| `422` | Invalid input or constraints unsupported by the selected solver. |
| `500` | A solver or validation failure. If HiGHS reports `infeasible`, the response preserves that status. An empty schedule satisfies every valid input, so backend infeasibility signals an internal issue. |
| `503` | A solve timed out without a verified schedule (`time_limit`), or all solve slots are occupied (`busy`). |

`execution_time_ms` covers solver work and independent validation. Request parsing, response serialization, and network time are outside that measurement.

## Optimization models

**Maximum flow.** Build a directed network `source → employees → shifts → sink`. Source-to-employee edges have capacity 1, available employee-to-shift edges have capacity 1, and shift-to-sink edges have capacity equal to demand. Integral flow on an employee-to-shift edge corresponds to one assignment. The maximum flow is the optimal capacitated bipartite matching.

The custom Edmonds–Karp implementation uses breadth-first search to find a shortest augmenting path and pushes its bottleneck capacity. Reverse residual edges let later paths undo earlier routing decisions. When no augmenting path exists, the max-flow/min-cut theorem guarantees optimality. The standard running time is $O(VE^2)$ with $O(V+E)$ space. Each solve builds independent residual state and reports flow on each original edge. [MIT network flow notes](https://ocw.mit.edu/courses/6-046j-design-and-analysis-of-algorithms-spring-2012/7c2927794e61bd70c14c07728fa54375_MIT6_046JS12_lec13.pdf)

**MILP.** PuLP creates binary variables $x_{e,s}$ for available employee–shift pairs. For each shift, $sum_e x_{e,s} le d_s$ caps staffing at demand. For each employee, $sum_s x_{e,s} le m_e$ caps assignments. For each employee and each shift start, the sum over eligible timed shifts active at that instant is at most one. Availability is encoded by which variables exist.

The first stage maximizes $sum_{e,s} x_{e,s}$. After HiGHS proves the coverage optimum $C^*$, the second stage fixes $sum_{e,s} x_{e,s}=C^*$ and maximizes $sum_{e,s} p_{e,s}x_{e,s}$. Both stages share one time budget. If the second stage times out, the solver can return the first-stage solution with proven coverage and an unproven preference optimum. Native HiGHS termination and primal solution statuses determine whether a run proved optimality or produced an incumbent. [HiGHS Python interface](https://ergo-code.github.io/HiGHS/stable/interfaces/python/example-py/)

## Architecture

```text
src/workforce_optimizer/
├── domain/model.py           Immutable inputs, invariants, and schedule metrics
├── algorithms/max_flow.py    Generic Edmonds–Karp implementation
├── solvers/                  Flow matching reduction and PuLP/HiGHS adapter
├── application/
│   ├── interfaces.py         Shared solver contract and failure statuses
│   ├── scheduler.py          Dependency-injected scheduling service
│   ├── solver_catalog.py     Solver capability descriptions
│   ├── validation.py         Independent feasibility checks
│   └── api.py                FastAPI routes and solver wiring
└── schemas.py                HTTP payloads and domain conversion
```

The core domain and graph algorithm use only the Python standard library. The validator checks assignment references, duplicates, availability, staffing, employee limits, time overlaps, and reported metrics against the original problem. Optimality comes from the max-flow guarantee or from HiGHS proving that the MILP reached its optimum.

## Checks

```bash
python -m pytest
python -m ruff check .
python -m ruff format --check .
python -m mypy
```

GitHub Actions installs the package and runs these checks with Python 3.12 on Linux and Windows. Tests cover residual rerouting, both objective stages, termination and timeout handling, deliberately invalid schedules, seeded cross-solver comparisons, and the HTTP contract.

## Benchmarks

```bash
python benchmarks/benchmark_solvers.py --repeats 5
```

The script writes `benchmark-results.csv`. Use `--output` to set a different path. It generates identical matching-compatible inputs for both solvers using seeds 2027 through 2029, warms up each case once, then reports median solver wall time over five runs. Timing includes graph or model construction and excludes independent validation and HTTP overhead. Density is observed eligible pairs divided by employees × shifts.

| Case | Employees | Shifts | Eligible pairs (density) | Optimal filled / demand | Max flow (ms) | MILP (ms) |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| Matching 1 | 40 | 12 | 88 (18.3%) | 36 / 48 | 1.829 | 25.886 |
| Matching 2 | 100 | 30 | 464 (15.5%) | 100 / 120 | 10.896 | 39.711 |
| Matching 3 | 200 | 60 | 2,925 (24.4%) | 200 / 240 | 70.914 | 185.448 |
| Weekend clinic, MILP only | 7 | 6 | 19 (45.2%) | 12 / 12 | — | 39.212 |

Measured on Windows 11 (build 26200), AMD Ryzen 5 5600H, Python 3.12.3, PuLP 3.3.2, and highspy 1.16.0. All runs in this sample returned `optimal`. The flow solver was faster on these three matching instances. The clinic row demonstrates timed shifts and preferences and is outside the solver comparison.

## Limits

| Environment variable | Default |
| --- | ---: |
| `WORKFORCE_MAX_EMPLOYEES` | 200 |
| `WORKFORCE_MAX_SHIFTS` | 100 |
| `WORKFORCE_MAX_ELIGIBLE_PAIRS` | 5,000 |
| `WORKFORCE_TIME_LIMIT_SECONDS` | 5, configurable up to 60 seconds |
| `WORKFORCE_MAX_CONCURRENT_SOLVES` | 2 per server process |

The time budget is cooperative for max flow and passed to HiGHS for its search, with remaining time recalculated after native model construction. Request decoding happens before the model-size checks. Concurrency and time limits cap optimization work per process. Public deployments would still need request-body limits and rate limiting at the ingress.

The service is stateless and synchronous and returns one schedule per request. Partial coverage is allowed. Equivalent optima can have different assignments. Labour rules, fairness policies, and schedule persistence are outside the model.
