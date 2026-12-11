from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Dict, List, Optional


@dataclass(frozen=True)
class Metadata:
    sp_objetivo: str
    base_datos: str
    base_url: str
    endpoint: str
    grpc_host: str
    grpc_service_method: str
    proto_filename: str = ""
    total_casos: int = 0
    total_grupos: int = 0
    microservicio: str = "desconocido"
    fecha_generacion: str = ""

    @property
    def rest_full_url(self) -> str:
        return f"{self.base_url.rstrip('/')}/{self.endpoint.lstrip('/')}"


@dataclass(frozen=True)
class TestCase:
    id: str
    nombre: str
    grupo: str
    severidad: str
    descripcion_escenario: str
    payload_rest: Dict[str, Any]
    resultado_esperado: Dict[str, Any]
    grpc_output: Dict[str, Any]
    parametros_entrada: Dict[str, Any] = field(default_factory=dict)
    precondiciones_sql: List[str] = field(default_factory=list)
    postcondiciones_sql: List[str] = field(default_factory=list)
    execution_mode: str = "DESCONOCIDO"
    execution_phase: Optional[Any] = None
    sp_exec_sql: str = ""

    @property
    def display_name(self) -> str:
        return f"{self.id} - {self.nombre}"


@dataclass(frozen=True)
class ParsedData:
    metadata: Metadata
    test_cases: List[TestCase]


@dataclass(frozen=True)
class TesterAssignment:
    tester_name: str
    test_cases: List[TestCase]
