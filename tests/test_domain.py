from datetime import UTC, datetime, timedelta, timezone

import pytest

from workforce_optimizer.domain.model import Employee, InvalidProblemError, SchedulingProblem, Shift

START = datetime(2026, 1, 12, 13, tzinfo=UTC)
END = START + timedelta(hours=4)


@pytest.mark.parametrize("identifier", ["", "  ", "\t"])
def test_blank_ids(identifier: str) -> None:
    with pytest.raises(InvalidProblemError, match="Employee ID"):
        Employee(identifier, frozenset())
    with pytest.raises(InvalidProblemError, match="Shift ID"):
        Shift(identifier, 1)


@pytest.mark.parametrize("staff", [-1, True])
def test_invalid_staffing(staff: int) -> None:
    with pytest.raises(InvalidProblemError, match="required_staff"):
        Shift("a", staff)


@pytest.mark.parametrize("maximum", [0, -1, True])
def test_invalid_maximum(maximum: int) -> None:
    with pytest.raises(InvalidProblemError, match="max_shifts"):
        Employee("a", frozenset(), max_shifts=maximum)


def test_problem_references_and_unique_ids() -> None:
    employee, shift = Employee("e", frozenset({"s"})), Shift("s", 1)
    with pytest.raises(InvalidProblemError, match="Employee IDs"):
        SchedulingProblem((employee, employee), (shift,))
    with pytest.raises(InvalidProblemError, match="Shift IDs"):
        SchedulingProblem((employee,), (shift, shift))
    with pytest.raises(InvalidProblemError, match="unknown shifts"):
        SchedulingProblem((employee,), ())
    assert SchedulingProblem((employee,), (shift,)).total_positions == 1
    assert SchedulingProblem((), (Shift("s", 0),)).total_positions == 0


@pytest.mark.parametrize(
    ("start", "end", "error"),
    [
        (START, None, "together"),
        (None, END, "together"),
        (START.replace(tzinfo=None), END, "offset"),
        (START, END.replace(tzinfo=None), "offset"),
        (START, START, "later"),
        (END, START, "later"),
    ],
)
def test_invalid_shift_interval(start: datetime | None, end: datetime | None, error: str) -> None:
    with pytest.raises(InvalidProblemError, match=error):
        Shift("a", 1, start, end)


def test_shift_normalizes_offsets() -> None:
    offset = timezone(timedelta(hours=-5))
    shift = Shift("a", 0, START.astimezone(offset), END)
    assert shift.start == START
    assert shift.start is not None and shift.start.tzinfo is UTC


@pytest.mark.parametrize("score", [-1001, 1001, True])
def test_invalid_preference_score(score: int) -> None:
    with pytest.raises(InvalidProblemError, match="Preference scores"):
        Employee("a", frozenset({"s"}), preferences={"s": score})


def test_preference_requires_availability_and_is_copied() -> None:
    preferences = {"s": -2}
    with pytest.raises(InvalidProblemError, match="available shifts"):
        Employee("a", frozenset(), preferences=preferences)
    employee = Employee("a", frozenset({"s"}), preferences=preferences)
    preferences["s"] = 1000
    assert employee.preferences["s"] == -2
