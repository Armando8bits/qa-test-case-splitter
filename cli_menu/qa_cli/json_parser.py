import json
from typing import Any, Dict, List

from .exceptions import (
    EmptyFileError,
    InvalidJsonError,
    MissingFieldError,
    MissingMetadataError,
    MissingTestCasesError,
)
from .logger_config import get_logger
from .models import Metadata, ParsedData, TestCase

logger = get_logger(__name__)

_REQUIRED_METADATA_FIELDS = (
    "sp_objetivo",
    "base_datos",
    "base_url",
    "endpoint",
    "grpc_host",
    "grpc_service_method",
)
_REQUIRED_CASE_FIELDS = ("id", "nombre")


class JsonParser:
    def parse(self, raw_content: str, proto_filename: str = "") -> ParsedData:
        content = self._validate_not_empty(raw_content)
        data = self._parse_json(content)
        metadata = self._extract_metadata(data, proto_filename)
        test_cases = self._extract_test_cases(data)
        logger.info("JSON parseado correctamente: %s casos.", len(test_cases))
        return ParsedData(metadata=metadata, test_cases=test_cases)

    @staticmethod
    def _validate_not_empty(raw_content: str) -> str:
        if raw_content is None or not raw_content.strip():
            raise EmptyFileError("El archivo cargado esta vacio.")
        return raw_content

    @staticmethod
    def _parse_json(content: str) -> Dict[str, Any]:
        try:
            parsed = json.loads(content)
        except json.JSONDecodeError as exc:
            raise InvalidJsonError(
                f"JSON invalido (linea {exc.lineno}, columna {exc.colno}): {exc.msg}"
            ) from exc

        if not isinstance(parsed, dict):
            raise InvalidJsonError(
                "El JSON debe tener como raiz un objeto con 'metadata' y 'casos_prueba'."
            )
        return parsed

    @staticmethod
    def _extract_metadata(data: Dict[str, Any], proto_filename: str = "") -> Metadata:
        metadata_raw = data.get("metadata")
        if not isinstance(metadata_raw, dict):
            raise MissingMetadataError("No existe la seccion 'metadata'.")

        missing = [field for field in _REQUIRED_METADATA_FIELDS if not metadata_raw.get(field)]
        if missing:
            raise MissingMetadataError(
                "Faltan campos obligatorios en metadata: " + ", ".join(missing)
            )

        return Metadata(
            sp_objetivo=metadata_raw["sp_objetivo"],
            base_datos=metadata_raw["base_datos"],
            base_url=metadata_raw["base_url"],
            endpoint=metadata_raw["endpoint"],
            grpc_host=metadata_raw["grpc_host"],
            grpc_service_method=metadata_raw["grpc_service_method"],
            proto_filename=proto_filename,
            total_casos=metadata_raw.get("total_casos", 0),
            total_grupos=metadata_raw.get("total_grupos", 0),
            microservicio=metadata_raw.get("microservicio", "desconocido"),
            fecha_generacion=metadata_raw.get("fecha_generacion", ""),
        )

    @staticmethod
    def _extract_test_cases(data: Dict[str, Any]) -> List[TestCase]:
        cases_raw = data.get("casos_prueba")
        if not isinstance(cases_raw, list) or not cases_raw:
            raise MissingTestCasesError("No existe la seccion 'casos_prueba' o esta vacia.")

        test_cases: List[TestCase] = []
        for index, case in enumerate(cases_raw):
            if not isinstance(case, dict):
                raise MissingFieldError(
                    f"El elemento de 'casos_prueba' en posicion {index} no es un objeto."
                )

            case_id = case.get("id", f"(posicion {index})")
            missing = [field for field in _REQUIRED_CASE_FIELDS if field not in case]
            if missing:
                raise MissingFieldError(
                    f"El caso '{case_id}' no contiene campos obligatorios: {', '.join(missing)}"
                )

            resultado_ejecucion = case.get("resultado_ejecucion") or {}
            sp_output = resultado_ejecucion.get("sp_output") or {}
            sp_exec_sql = sp_output.get("sql_ejecutado") or ""
            parametros_entrada = case.get("parametros_entrada") or {}
            payload_rest = case.get("payload_rest")
            if payload_rest is None:
                payload_rest = parametros_entrada

            test_cases.append(
                TestCase(
                    id=case["id"],
                    nombre=case.get("nombre", ""),
                    grupo=case.get("grupo") or "Sin Grupo",
                    severidad=case.get("severidad") or "N/A",
                    descripcion_escenario=case.get("descripcion_escenario", ""),
                    payload_rest=payload_rest,
                    resultado_esperado=case.get("resultado_esperado") or {},
                    grpc_output=case.get("grpc_output") or {},
                    parametros_entrada=parametros_entrada,
                    precondiciones_sql=case.get("precondiciones_sql") or [],
                    postcondiciones_sql=case.get("postcondiciones_sql") or [],
                    execution_mode=case.get("execution_mode") or "DESCONOCIDO",
                    execution_phase=case.get("execution_phase"),
                    sp_exec_sql=sp_exec_sql,
                )
            )
        return test_cases
