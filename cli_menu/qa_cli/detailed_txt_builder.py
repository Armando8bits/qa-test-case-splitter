import io
import json
import re
import zipfile
from typing import List

from .models import Metadata, TesterAssignment

_INVALID_FILENAME_CHARS = re.compile(r'[\\/:*?"<>|]')


class DetailedTxtBuilder:
    def build(self, metadata: Metadata, assignments: List[TesterAssignment]) -> bytes:
        buffer = io.BytesIO()
        with zipfile.ZipFile(buffer, mode="w", compression=zipfile.ZIP_DEFLATED) as zip_file:
            for assignment in assignments:
                folder_name = self._safe_filename(assignment.tester_name)
                for case in assignment.test_cases:
                    filename = f"{folder_name}/{self._safe_filename(case.display_name)}.txt"
                    content = self._build_detailed_content(metadata, case)
                    zip_file.writestr(filename, content)
        return buffer.getvalue()

    @staticmethod
    def _safe_filename(name: str) -> str:
        cleaned = _INVALID_FILENAME_CHARS.sub("_", name).strip()
        return cleaned or "sin_nombre"

    def _build_detailed_content(self, metadata: Metadata, case) -> str:
        lines: List[str] = []
        lines.append("#### Ejecucion Sybase")
        lines.extend([""] * 6)
        if case.precondiciones_sql:
            lines.append("-- Precondiciones SQL:")
            lines.extend(case.precondiciones_sql)
            lines.append("")
        if case.sp_exec_sql:
            lines.append("-- Ejecucion del SP:")
            lines.append(case.sp_exec_sql)
            lines.append("")
        if case.postcondiciones_sql:
            lines.append("-- Postcondiciones SQL:")
            lines.extend(case.postcondiciones_sql)
            lines.append("")

        lines.extend([""] * 6)
        lines.append("#### Ejecucion Rest")
        lines.extend([""] * 6)
        lines.append(f"POST {metadata.rest_full_url}")
        lines.append("Content-Type: application/json")
        lines.append("")
        lines.append(json.dumps(case.payload_rest, ensure_ascii=False, indent=2))
        lines.append("")
        lines.append("-- Resultado esperado:")
        lines.append(json.dumps(case.resultado_esperado, ensure_ascii=False, indent=2))

        lines.extend([""] * 6)
        lines.append("### Ejecucion GRPC")
        lines.extend([""] * 6)
        filtered_payload = self._remove_null_fields(case.payload_rest)
        data_json = json.dumps(filtered_payload, ensure_ascii=False, separators=(",", ": "))
        grpcurl_command = (
            f"grpcurl -insecure -emit-defaults -import-path ./ "
            f"-proto {metadata.proto_filename} -d '{data_json}' "
            f"{metadata.grpc_host} {metadata.grpc_service_method}"
        )
        lines.append(grpcurl_command)
        lines.append("")
        lines.append("-- Respuesta esperada (grpc_output):")
        lines.append(json.dumps(case.grpc_output, ensure_ascii=False, indent=2))
        return "\n".join(lines) + "\n"

    @staticmethod
    def _remove_null_fields(data):
        if isinstance(data, dict):
            return {
                key: DetailedTxtBuilder._remove_null_fields(value)
                for key, value in data.items()
                if value is not None
            }
        if isinstance(data, list):
            return [
                DetailedTxtBuilder._remove_null_fields(item) for item in data if item is not None
            ]
        return data
