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

### Two approaches, one scheduling problem

| | Network flow | MILP |
|---|---|---|
| Implementation | Custom Edmonds–Karp | PuLP model solved with HiGHS |
| Employee assignment | At most one shift per employee | Multiple shifts per employee |
| Employee availability | Yes | Yes |
| Shift staffing capacity | Yes | Yes |
| Overlapping-shift constraints | Not supported | Supported |
| Assignment preferences | Not supported | Secondary objective |
| Primary goal | Maximum coverage | Maximum coverage |

**Why two solvers?** A specialized graph algorithm solves the basic matching problem efficiently and transparently. Once employees can take multiple shifts, schedules overlap, and preferences matter, MILP expresses the additional constraints without distorting the original matching model.

### The mathematics, briefly

In the flow model, a source connects to employee vertices (capacity 1); eligible employee-to-shift edges carry capacity 1; and each shift connects to the sink with capacity equal to its staffing requirement. **Maximum flow = maximum number of positions filled.** Residual edges allow earlier assignments to be rerouted, and original-edge flows identify the final employee–shift matches.

In the MILP model, binary variable \(x_{es}\) indicates whether employee \(e\) works shift \(s\). The solver enforces availability, staffing capacities, assignment limits, and time conflicts. It uses **lexicographic optimization**: prove the best coverage first, then improve assignment preferences without reducing that coverage.

## Try it locally

**Requirements:** Python 3.12+ and a working Python package installer.

```powershell
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install ".[dev]"
.\.venv\Scripts\python.exe -m uvicorn workforce_optimizer.application.api:app
```

Then open [http://127.0.0.1:8000/docs](http://127.0.0.1:8000/docs) to explore the API and execute the included example requests.

| Endpoint | Purpose |
|---|---|
| `GET /health` | Service health |
| `GET /api/v1/solvers` | Available solvers and capabilities |
| `POST /api/v1/schedules/solve` | Solve a scheduling problem |

The repository also includes a **weekend clinic scheduling example** illustrating the MILP solver. Refer to the API documentation for the exact request fields and options.

## Results and verification

**Matching-compatible benchmark — 200 employees, 60 shifts**

| Solver | Median solver time |
|---|---:|
| Custom max flow | **70.9 ms** |
| MILP (PuLP / HiGHS) | **185.4 ms** |

Both solvers proved the same optimal coverage across the three matching benchmark instances. In a separate weekend-clinic MILP example, the solver filled **12 of 12 positions**, with a **39.2 ms** median solver time.

*These are Codex-reported local measurements, not independent or general performance guarantees. They exclude validation and HTTP overhead; runtime depends on hardware, model size, and input structure.*

**Verification reported for the completed implementation:**

- **100 tests passed; 0 failed**
- Ruff lint and formatting checks passed
- mypy reported no issues across 20 files
- Example requests returned HTTP 200 on a live Uvicorn server
- GitHub Actions workflow syntax passed `actionlint`; a GitHub-hosted run has not yet been confirmed

Run the tests locally:

```powershell
.\.venv\Scripts\python.exe -m pytest
```

## Design boundaries

This is a focused **stateless optimization service**, not a workforce-management SaaS. It does not manage payroll, labor-law compliance, employee accounts, persistence, or fairness policies. Partial coverage is valid when full staffing is impossible. API-side problem sizes, solve times, and concurrent solves are bounded; a public deployment would also need ingress request-body limits and rate limiting.

**Project focus:** algorithm implementation, mathematical modeling, clean solver interfaces, verifiable outcomes, and API engineering.
