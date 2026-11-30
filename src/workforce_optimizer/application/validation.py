from collections import Counter, defaultdict
from datetime import datetime

from workforce_optimizer.domain.model import EmployeeAssignment, Schedule, SchedulingProblem


class InvalidScheduleError(RuntimeError):
    """A solver's output failed independent feasibility validation."""


class ScheduleValidator:
    """Validate assignments and their metrics against the original input."""

    def validate(self, problem: SchedulingProblem, schedule: Schedule) -> None:
        employees = {employee.id: employee for employee in problem.employees}
        shifts = {shift.id: shift for shift in problem.shifts}
        seen: set[EmployeeAssignment] = set()
        employee_counts: Counter[str] = Counter()
        shift_counts: Counter[str] = Counter()
        intervals: defaultdict[str, list[tuple[datetime, datetime]]] = defaultdict(list)

        for assignment in schedule.employee_assignments:
            employee = employees.get(assignment.employee_id)
            shift = shifts.get(assignment.shift_id)
            if employee is None:
                raise InvalidScheduleError(f"Unknown employee {assignment.employee_id!r}")
            if shift is None:
                raise InvalidScheduleError(f"Unknown shift {assignment.shift_id!r}")
            if assignment in seen:
                raise InvalidScheduleError(f"Duplicate assignment {assignment}")
            if shift.id not in employee.available_shifts:
                raise InvalidScheduleError(
                    f"Employee {employee.id!r} is unavailable for {shift.id!r}"
                )

            seen.add(assignment)
            employee_counts[employee.id] += 1
            shift_counts[shift.id] += 1
            if employee_counts[employee.id] > employee.max_shifts:
                raise InvalidScheduleError(
                    f"Employee {employee.id!r} exceeds their assignment limit"
                )
            if shift_counts[shift.id] > shift.required_staff:
                raise InvalidScheduleError(f"Shift {shift.id!r} exceeds staffing capacity")
            if shift.start is not None and shift.end is not None:
                intervals[employee.id].append((shift.start, shift.end))

        for employee_id, assigned_intervals in intervals.items():
            previous_end: datetime | None = None
            for start, end in sorted(assigned_intervals):
                if previous_end is not None and start < previous_end:
                    raise InvalidScheduleError(f"Employee {employee_id!r} has overlapping shifts")
                previous_end = end

        filled, total = len(seen), sum(shift.required_staff for shift in problem.shifts)
        if type(schedule.positions_filled) is not int or schedule.positions_filled != filled:
            raise InvalidScheduleError("Reported filled positions differ from the assignment count")
        if type(schedule.total_positions) is not int or schedule.total_positions != total:
            raise InvalidScheduleError("Reported total positions differ from staffing demand")
        if schedule.coverage != (filled / total if total else 1.0):
            raise InvalidScheduleError("Reported coverage differs from actual coverage")
        if schedule.unfilled_positions != total - filled:
            raise InvalidScheduleError("Reported unfilled positions differ from actual demand")
