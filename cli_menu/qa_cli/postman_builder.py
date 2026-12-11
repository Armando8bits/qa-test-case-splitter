import json
import uuid
from typing import Any, Dict, List

from .models import Metadata, TestCase, TesterAssignment


class PostmanCollectionBuilder:
    SCHEMA_URL = "https://schema.getpostman.com/json/collection/v2.1.0/collection.json"

    def build(self, metadata: Metadata, assignments: List[TesterAssignment]) -> Dict[str, Any]:
        folders = [
            {
                "name": assignment.tester_name,
                "item": [self._build_request_item(metadata, case) for case in assignment.test_cases],
            }
            for assignment in assignments
        ]
        return {
            "info": {
                "_postman_id": str(uuid.uuid4()),
                "name": f"REST - {metadata.sp_objetivo}",
                "description": (
                    f"Coleccion generada automaticamente para el SP '{metadata.sp_objetivo}' "
                    f"sobre la base de datos '{metadata.base_datos}'. Organizada por tester."
                ),
                "schema": self.SCHEMA_URL,
            },
            "item": folders,
        }

    def _build_request_item(self, metadata: Metadata, case: TestCase) -> Dict[str, Any]:
        return {
            "name": case.display_name,
            "request": {
                "method": "POST",
                "header": [{"key": "Content-Type", "value": "application/json", "type": "text"}],
                "body": {
                    "mode": "raw",
                    "raw": json.dumps(case.payload_rest, ensure_ascii=False, indent=2),
                    "options": {"raw": {"language": "json"}},
                },
                "url": {
                    "raw": metadata.rest_full_url,
                    "host": [metadata.base_url],
                    "path": [segment for segment in metadata.endpoint.split("/") if segment],
                },
                "description": f"Grupo: {case.grupo} | Severidad: {case.severidad}",
            },
            "response": [],
        }
