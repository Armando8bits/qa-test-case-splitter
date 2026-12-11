from typing import List

from .exceptions import InvalidTesterAssignmentError
from .models import TestCase, TesterAssignment


class TesterAssigner:
    def assign(self, test_cases: List[TestCase], tester_names: List[str]) -> List[TesterAssignment]:
        total_cases = len(test_cases)
        total_testers = len(tester_names)

        if total_testers == 0:
            raise InvalidTesterAssignmentError("Debes indicar al menos un tester.")
        if any(not name.strip() for name in tester_names):
            raise InvalidTesterAssignmentError("Todos los testers deben tener nombre.")
        if total_testers > total_cases:
            raise InvalidTesterAssignmentError(
                f"Testers ({total_testers}) no puede ser mayor que casos ({total_cases})."
            )

        base_size, remainder = divmod(total_cases, total_testers)
        assignments: List[TesterAssignment] = []
        start = 0
        for index, name in enumerate(tester_names):
            size = base_size + (1 if index < remainder else 0)
            end = start + size
            assignments.append(
                TesterAssignment(tester_name=name.strip(), test_cases=test_cases[start:end])
            )
            start = end
        return assignments
