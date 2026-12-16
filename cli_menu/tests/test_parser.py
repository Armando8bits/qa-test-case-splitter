"""Pruebas del parser de JSON: errores de validación y valores por defecto. Ejecutar:  python -m unittest discover -s cli_menu/tests -v"""
from __future__ import annotations

import copy
import json
import sys
import unittest
from pathlib import Path

CLI_DIR = Path(__file__).resolve().parents[1]
import atexit
import os
import shutil
import tempfile
if "QA_LOG_FILE" not in os.environ:  # los logs de las pruebas van a una carpeta temporal, no a logs/
    _log_dir = tempfile.mkdtemp(prefix="qa_tests_")
    os.environ["QA_LOG_FILE"] = os.path.join(_log_dir, "test.log")
    atexit.register(shutil.rmtree, _log_dir, True)
sys.path.insert(0, str(CLI_DIR))
from qa_cli.exceptions import (  # noqa: E402
    EmptyFileError,
    InvalidJsonError,
    MissingFieldError,
    MissingMetadataError,
    MissingTestCasesError,
)
from qa_cli.json_parser import JsonParser  # noqa: E402

VALID = {
    "metadata": {
        "sp_objetivo": "SP_X", "base_datos": "DB", "base_url": "http://h",
        "endpoint": "/e", "grpc_host": "h:50051", "grpc_service_method": "a.B/C",
    },
    "casos_prueba": [{"id": "TC1", "nombre": "caso uno"}],
}


def parse(doc) -> object:
    raw = doc if isinstance(doc, str) else json.dumps(doc)
    return JsonParser().parse(raw, "x.proto")


def doc_without(section: str) -> dict:
    d = copy.deepcopy(VALID)
    del d[section]
    return d


class ErrorTests(unittest.TestCase):
    def test_empty_or_blank_content(self):
        for raw in ("", "   \n\t", None):
            with self.subTest(raw=raw), self.assertRaises(EmptyFileError):
                JsonParser().parse(raw, "x.proto")

    def test_invalid_json_reports_line_and_column(self):
        with self.assertRaises(InvalidJsonError) as ctx:
            parse('{\n  "metadata": ,\n}')
        self.assertIn("linea 2", str(ctx.exception))

    def test_root_must_be_object(self):
        for raw in ("[1, 2]", '"texto"', "42", "null"):
            with self.subTest(raw=raw), self.assertRaises(InvalidJsonError):
                parse(raw)

    def test_missing_metadata_section(self):
        with self.assertRaises(MissingMetadataError):
            parse(doc_without("metadata"))

    def test_metadata_must_be_object(self):
        d = copy.deepcopy(VALID)
        d["metadata"] = ["no", "objeto"]
        with self.assertRaises(MissingMetadataError):
            parse(d)

    def test_each_required_metadata_field_is_checked(self):
        for field in ("sp_objetivo", "base_datos", "base_url", "endpoint", "grpc_host", "grpc_service_method"):
            with self.subTest(field=field):
                d = copy.deepcopy(VALID)
                del d["metadata"][field]
                with self.assertRaises(MissingMetadataError) as ctx:
                    parse(d)
                self.assertIn(field, str(ctx.exception))

    def test_empty_string_metadata_field_counts_as_missing(self):
        d = copy.deepcopy(VALID)
        d["metadata"]["grpc_host"] = ""
        with self.assertRaises(MissingMetadataError) as ctx:
            parse(d)
        self.assertIn("grpc_host", str(ctx.exception))

    def test_missing_cases_section(self):
        with self.assertRaises(MissingTestCasesError):
            parse(doc_without("casos_prueba"))

    def test_cases_must_be_non_empty_list(self):
        for value in ([], "no lista", {"id": "TC1"}, None):
            with self.subTest(value=value):
                d = copy.deepcopy(VALID)
                d["casos_prueba"] = value
                with self.assertRaises(MissingTestCasesError):
                    parse(d)

    def test_case_that_is_not_an_object_reports_position(self):
        d = copy.deepcopy(VALID)
        d["casos_prueba"] = [{"id": "TC0", "nombre": "ok"}, "suelto"]
        with self.assertRaises(MissingFieldError) as ctx:
            parse(d)
        self.assertIn("posicion 1", str(ctx.exception))

    def test_case_missing_id_or_nombre(self):
        for field in ("id", "nombre"):
            with self.subTest(field=field):
                d = copy.deepcopy(VALID)
                del d["casos_prueba"][0][field]
                with self.assertRaises(MissingFieldError) as ctx:
                    parse(d)
                self.assertIn(field, str(ctx.exception))

    def test_case_without_id_is_named_by_position(self):
        d = copy.deepcopy(VALID)
        d["casos_prueba"] = [{"nombre": "sin id"}]
        with self.assertRaises(MissingFieldError) as ctx:
            parse(d)
        self.assertIn("(posicion 0)", str(ctx.exception))


class DefaultsTests(unittest.TestCase):
    def test_optional_metadata_defaults(self):
        m = parse(VALID).metadata
        self.assertEqual((m.total_grupos, m.microservicio, m.fecha_generacion), (0, "desconocido", ""))
        self.assertEqual(m.proto_filename, "x.proto")

    def test_optional_metadata_values_are_kept(self):
        d = copy.deepcopy(VALID)
        d["metadata"].update(total_grupos=3, microservicio="pagos", fecha_generacion="2026-01-01")
        m = parse(d).metadata
        self.assertEqual((m.total_grupos, m.microservicio, m.fecha_generacion), (3, "pagos", "2026-01-01"))

    def test_case_defaults_when_optional_fields_absent(self):
        case = parse(VALID).test_cases[0]
        self.assertEqual(case.grupo, "Sin Grupo")
        self.assertEqual(case.severidad, "N/A")
        self.assertEqual(case.execution_mode, "DESCONOCIDO")
        self.assertEqual(case.precondiciones_sql, [])
        self.assertEqual(case.postcondiciones_sql, [])
        self.assertEqual(case.sp_exec_sql, "")
        self.assertEqual(case.resultado_esperado, {})
        self.assertEqual(case.grpc_output, {})

    def test_null_optional_values_become_defaults(self):
        d = copy.deepcopy(VALID)
        d["casos_prueba"][0].update(grupo=None, severidad=None, precondiciones_sql=None,
                                    resultado_esperado=None, execution_mode=None)
        case = parse(d).test_cases[0]
        self.assertEqual((case.grupo, case.severidad, case.execution_mode), ("Sin Grupo", "N/A", "DESCONOCIDO"))
        self.assertEqual((case.precondiciones_sql, case.resultado_esperado), ([], {}))

    def test_payload_falls_back_to_parametros_entrada(self):
        d = copy.deepcopy(VALID)
        d["casos_prueba"][0]["parametros_entrada"] = {"a": 1}
        case = parse(d).test_cases[0]
        self.assertEqual(case.payload_rest, {"a": 1})

    def test_explicit_payload_wins_over_parametros_entrada(self):
        d = copy.deepcopy(VALID)
        d["casos_prueba"][0]["parametros_entrada"] = {"a": 1}
        d["casos_prueba"][0]["payload_rest"] = {"b": 2}
        self.assertEqual(parse(d).test_cases[0].payload_rest, {"b": 2})

    def test_sp_exec_sql_read_from_nested_output(self):
        d = copy.deepcopy(VALID)
        d["casos_prueba"][0]["resultado_ejecucion"] = {"sp_output": {"sql_ejecutado": "exec SP_X"}}
        self.assertEqual(parse(d).test_cases[0].sp_exec_sql, "exec SP_X")

    def test_nested_output_missing_levels_do_not_crash(self):
        d = copy.deepcopy(VALID)
        d["casos_prueba"][0]["resultado_ejecucion"] = {"sp_output": None}
        self.assertEqual(parse(d).test_cases[0].sp_exec_sql, "")


if __name__ == "__main__":
    unittest.main()
