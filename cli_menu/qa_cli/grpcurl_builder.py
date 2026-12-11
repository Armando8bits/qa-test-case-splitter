import io
import json
import re
import zipfile
from typing import List

from .models import Metadata, TesterAssignment

_INVALID_FILENAME_CHARS = re.compile(r'[\\/:*?"<>|]')


class GrpcurlCommandBuilder:
    def build(self, metadata: Metadata, assignments: List[TesterAssignment]) -> bytes:
        buffer = io.BytesIO()
        with zipfile.ZipFile(buffer, mode="w", compression=zipfile.ZIP_DEFLATED) as zip_file:
            for assignment in assignments:
                folder_name = self._safe_filename(assignment.tester_name)
                filename = f"{folder_name}/comandos_grpcurl.txt"
                content = self._build_tester_commands(metadata, assignment)
                zip_file.writestr(filename, content)
        return buffer.getvalue()

    @staticmethod
    def _safe_filename(name: str) -> str:
        cleaned = _INVALID_FILENAME_CHARS.sub("_", name).strip()
        return cleaned or "sin_nombre"

    def _build_tester_commands(self, metadata: Metadata, assignment: TesterAssignment) -> str:
        lines = [
            f"COMANDOS GRPCURL - {assignment.tester_name}",
            f"Total de casos asignados: {len(assignment.test_cases)}",
            f"Archivo proto: {metadata.proto_filename}",
            "=" * 100,
            "",
        ]
        for case in assignment.test_cases:
            lines.append("")
            lines.append("=" * 100)
            lines.append(f"# {case.display_name}")
            lines.append(f"# Grupo: {case.grupo} | Severidad: {case.severidad}")
            lines.append("=" * 100)
            lines.append("")
            command = self._build_compact_grpcurl_command(metadata, case)
            lines.append(command)
            lines.append("")
            lines.append("# Respuesta esperada:")
            lines.append(json.dumps(case.grpc_output, ensure_ascii=False))
            lines.append("")
        return "\n".join(lines) + "\n"

    def _build_compact_grpcurl_command(self, metadata: Metadata, case) -> str:
        filtered_payload = self._remove_null_fields(case.payload_rest)
        data_json = json.dumps(filtered_payload, ensure_ascii=False, separators=(",", ": "))
        return (
            f"grpcurl -insecure -emit-defaults -import-path ./ "
            f"-proto {metadata.proto_filename} -d '{data_json}' "
            f"{metadata.grpc_host} {metadata.grpc_service_method}"
        )

    @staticmethod
    def _remove_null_fields(data):
        if isinstance(data, dict):
            return {
                key: GrpcurlCommandBuilder._remove_null_fields(value)
                for key, value in data.items()
                if value is not None
            }
        if isinstance(data, list):
            return [
                GrpcurlCommandBuilder._remove_null_fields(item) for item in data if item is not None
            ]
        return data
