import io
import re
import zipfile
from typing import List

from .models import TesterAssignment

_INVALID_FILENAME_CHARS = re.compile(r'[\\/:*?"<>|]')


class TxtReportBuilder:
    def build(self, assignments: List[TesterAssignment]) -> bytes:
        buffer = io.BytesIO()
        with zipfile.ZipFile(buffer, mode="w", compression=zipfile.ZIP_DEFLATED) as zip_file:
            for assignment in assignments:
                filename = f"{self._safe_filename(assignment.tester_name)}.txt"
                zip_file.writestr(filename, self._build_tester_content(assignment))
        return buffer.getvalue()

    @staticmethod
    def _safe_filename(name: str) -> str:
        cleaned = _INVALID_FILENAME_CHARS.sub("_", name).strip()
        return cleaned or "tester_sin_nombre"

    def _build_tester_content(self, assignment: TesterAssignment) -> str:
        lines: List[str] = [
            f"DISTRIBUCION DE EJECUCION - {assignment.tester_name}",
            f"Total de casos asignados: {len(assignment.test_cases)}",
            "=" * 80,
        ]
        for case in assignment.test_cases:
            lines.append("")
            lines.append("=" * 80)
            lines.append(f"CASO: {case.display_name}")
            lines.append("=" * 80)
            lines.append("")
            lines.append("--- PRECONDICIONES ---")
            lines.append(self._join_sql(case.precondiciones_sql))
            lines.append("")
            lines.append("--- EJECUCION DEL SP ---")
            lines.append(case.sp_exec_sql or "N/A")
            lines.append("")
            lines.append("--- POSTCONDICIONES ---")
            lines.append(self._join_sql(case.postcondiciones_sql))
        return "\n".join(lines) + "\n"

    @staticmethod
    def _join_sql(statements: List[str]) -> str:
        return "\n".join(statements) if statements else "N/A"
