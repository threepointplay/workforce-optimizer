"""
Read-only domain objects.
"""
from dataclasses import dataclass


class InvalidProblemError(ValueError):
    """Input problem violates a domain invariant."""

@dataclass(frozen=True, slots=True)
class Employee: 
    """
    Represents an employee working in the workforce. 

    Attributes: 
        id: the unique identifier identifying this employee
        avaliable_shift_ids: the ids of all shifts this employee is able to work 
    """
    id: str 
    available_shifts: frozenset[str]

    def __post_init__(self) -> None:
        if not self.id.strip():
            raise InvalidProblemError("Employee ID cannot be empty")

@dataclass(frozen=True, slots=True)
class Shift:
    """
    Represents a single shift which needs employees to be scheduled to meet its staffing capacity.

    Attributes:
        id: the unique identifier identifying this shift
        required_staff: the required amount of staff for this shift
    """
    id: str
    required_staff: int

    def __post_init__(self) -> None:
        if not self.id.strip():
            raise InvalidProblemError("Shift ID cannot be empty")

@dataclass(frozen=True, slots=True)
class EmployeeAssignment:
    """
    Compact dataclass representing a single employee-to-shift assignment.

    Attributes:
        employee_id: the employee assigned to this shift
        shift_id: the shift the employee is assigned to
    """
    employee_id: str
    shift_id: str

@dataclass(frozen=True, slots=True)
class Schedule:
    """
    A proposed schedule resulting from the completion of a scheduling algorithm.

    Attributes:
        employee_assignments: the employee-to-shift assignments
        algorithm: the algorithm used to generate this Schedule
        positions_filled: the positions that were successfully filled
        total_positions: the total avaliable positions that this Schedule has avaliable
    """

    employee_assignments: tuple[EmployeeAssignment, ...]
    algorithm: str
    positions_filled: int
    total_positions: int

    @property
    def coverage(self) -> float:
        """Return the % coverage of this Schedule."""
        return self.positions_filled / self.total_positions if self.total_positions != 0 else 1.0

@dataclass(frozen=True, slots=True)
class SchedulingProblem:
    """
    Represents a problem that needs the optimal schedule. 

    Attributes:
        employees: the list of all employees
        shifts: the list of all shifts
    """
    employees: tuple[Employee, ...]
    shifts: tuple[Shift, ...]

    def __post_init(self) -> None:
        if not self.employees or not self.shifts:
            raise InvalidProblemError("Employees and shifts must not be empty")

        # Check duplicate ids 
        employee_ids = [employee.id for employee in self.employees]
        shift_ids = [shift.id for shift in self.shifts]

        if len(employee_ids) != len(set(employee_ids)):
            raise InvalidProblemError("Employee IDs must all be unique")

        if len(shift_ids) != len(set(shift_ids)):
            raise InvalidProblemError ("Shift IDs must all be unique")

        # Check that each employee's avaliable shifts are shifts that exist
        exist_shifts = set(shift_ids)
        for employee in self.employees:
            set_difference = employee.available_shifts - exist_shifts 
            if set_difference: 
                raise InvalidProblemError("Employees cannot be avaliable for shifts that do not exist")