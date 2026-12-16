"""Pruebas del menú interactivo del CLI (entradas simuladas, sin escribir en output/). Ejecutar:  python -m unittest discover -s cli_menu/tests -v"""
from __future__ import annotations

import contextlib
import io
import json
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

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
import main as cli  # noqa: E402
from qa_cli import ArtifactManager  # noqa: E402
from qa_cli.json_parser import JsonParser  # noqa: E402

DOC = {
    "metadata": {
        "sp_objetivo": "SP_X", "base_datos": "DB", "base_url": "http://h",
        "endpoint": "/e", "grpc_host": "h:50051", "grpc_service_method": "a.B/C",
    },
    "casos_prueba": [{"id": f"TC{i}", "nombre": f"caso {i}"} for i in range(4)],
}


def run(fn, *args, inputs=()):
    """Ejecuta una función del menú con entradas simuladas y devuelve (salida, estado)."""
    buf = io.StringIO()
    with mock.patch("builtins.input", side_effect=list(inputs)), contextlib.redirect_stdout(buf):
        fn(*args)
    return buf.getvalue()


class MenuTestCase(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        root = Path(self.tmp.name)
        self.json = root / "casos.json"
        self.json.write_text(json.dumps(DOC), encoding="utf-8")
        self.proto = root / "servicio.proto"
        self.proto.write_text('syntax = "proto3";\n', encoding="utf-8")
        self.out = root / "salida"
        patcher = mock.patch.object(cli, "OUTPUT_DIR", self.out)
        patcher.start()
        self.addCleanup(patcher.stop)
        self.addCleanup(self.tmp.cleanup)

    def loaded_state(self, doc=None):
        """Estado con un JSON válido cargado (se usa para probar los pasos siguientes)."""
        state = cli.CliState()
        if doc is None:
            state.parsed_data = JsonParser().parse(json.dumps(DOC), "servicio.proto")
        else:
            state.parsed_data = JsonParser().parse(json.dumps(doc), "servicio.proto")
        return state


class LoadFilesTests(MenuTestCase):
    def load(self, state, json_path, proto_path):
        return run(cli._load_files, state, inputs=[str(json_path), str(proto_path)])

    def test_success_sets_state_and_resets_testers(self):
        state = cli.CliState()
        state.tester_names = ["viejo"]
        out = self.load(state, self.json, self.proto)
        self.assertIsNotNone(state.parsed_data)
        self.assertEqual((state.json_filename, state.proto_filename), ("casos.json", "servicio.proto"))
        self.assertEqual(state.tester_names, [])
        self.assertIn("validado correctamente", out)

    def test_quoted_paths_are_accepted(self):
        state = cli.CliState()
        self.load(state, f'"{self.json}"', f'"{self.proto}"')
        self.assertIsNotNone(state.parsed_data)

    def test_missing_json_leaves_state_untouched(self):
        state = cli.CliState()
        out = self.load(state, self.tmp.name + "/no.json", self.proto)
        self.assertIsNone(state.parsed_data)
        self.assertIn("JSON no existe", out)

    def test_missing_proto_leaves_state_untouched(self):
        state = cli.CliState()
        out = self.load(state, self.json, self.tmp.name + "/no.proto")
        self.assertIsNone(state.parsed_data)
        self.assertIn("proto no existe", out)

    def test_directory_is_not_a_file(self):
        state = cli.CliState()
        out = self.load(state, self.tmp.name, self.proto)
        self.assertIn("JSON no existe", out)

    def test_non_utf8_json(self):
        self.json.write_bytes(b"\xff\xfe\x00")
        state = cli.CliState()
        out = self.load(state, self.json, self.proto)
        self.assertIsNone(state.parsed_data)
        self.assertIn("UTF-8", out)

    def test_invalid_json_reports_error_and_keeps_previous_data(self):
        state = self.loaded_state()
        self.json.write_text("{ roto", encoding="utf-8")
        out = self.load(state, self.json, self.proto)
        self.assertIn("ERROR", out)
        self.assertEqual(state.json_filename, None)  # no se sobrescribió con datos inválidos
        self.assertEqual(len(state.parsed_data.test_cases), 4)

    def test_semantic_error_is_reported(self):
        self.json.write_text(json.dumps({"metadata": {}, "casos_prueba": []}), encoding="utf-8")
        state = cli.CliState()
        out = self.load(state, self.json, self.proto)
        self.assertIn("ERROR", out)
        self.assertIsNone(state.parsed_data)


class ConfigureTestersTests(MenuTestCase):
    def test_requires_loaded_file(self):
        out = run(cli._configure_testers, cli.CliState())
        self.assertIn("Primero debes cargar", out)

    def test_requires_at_least_two_cases(self):
        doc = json.loads(json.dumps(DOC))
        doc["casos_prueba"] = doc["casos_prueba"][:1]
        out = run(cli._configure_testers, self.loaded_state(doc))
        self.assertIn("al menos", out)

    def test_count_must_be_integer(self):
        state = self.loaded_state()
        out = run(cli._configure_testers, state, inputs=["dos"])
        self.assertIn("numero entero", out)
        self.assertEqual(state.tester_names, [])

    def test_count_out_of_range(self):
        for raw in ("1", "0", "5", "-3"):
            with self.subTest(raw=raw):
                state = self.loaded_state()
                out = run(cli._configure_testers, state, inputs=[raw])
                self.assertIn("fuera de rango", out)
                self.assertEqual(state.tester_names, [])

    def test_valid_names_are_stored(self):
        state = self.loaded_state()
        out = run(cli._configure_testers, state, inputs=["2", "Ana", "Beto"])
        self.assertEqual(state.tester_names, ["Ana", "Beto"])
        self.assertIn("configurados", out)

    def test_duplicate_names_are_renamed_with_warning(self):
        state = self.loaded_state()
        out = run(cli._configure_testers, state, inputs=["2", "Ana", "Ana"])
        self.assertEqual(state.tester_names, ["Ana 1", "Ana 2"])
        self.assertIn("AVISO", out)

    def test_empty_name_is_rejected_and_keeps_previous_testers(self):
        state = self.loaded_state()
        state.tester_names = ["Previo1", "Previo2"]
        out = run(cli._configure_testers, state, inputs=["2", "Ana", "  "])
        self.assertIn("ERROR", out)
        self.assertEqual(state.tester_names, ["Previo1", "Previo2"])

    def test_name_longer_than_limit_is_rejected(self):
        state = self.loaded_state()
        out = run(cli._configure_testers, state, inputs=["2", "Ana", "x" * (cli.MAX_NAME_LENGTH + 1)])
        self.assertIn("caracteres", out)
        self.assertEqual(state.tester_names, [])

    def test_reconfiguring_clears_previous_artifacts(self):
        state = self.loaded_state()
        state.artifacts = object()
        state.assignments = ["algo"]
        run(cli._configure_testers, state, inputs=["2", "Ana", "Beto"])
        self.assertIsNone(state.artifacts)
        self.assertIsNone(state.assignments)


class GenerateTests(MenuTestCase):
    def test_requires_loaded_file(self):
        out = run(cli._generate_artifacts, cli.CliState())
        self.assertIn("Primero debes cargar", out)

    def test_requires_testers(self):
        out = run(cli._generate_artifacts, self.loaded_state())
        self.assertIn("Primero debes configurar testers", out)

    def test_success_writes_four_files_and_stores_assignments(self):
        state = self.loaded_state()
        state.tester_names = ["Ana", "Beto"]
        out = run(cli._generate_artifacts, state)
        self.assertEqual(len(state.assignments), 2)
        self.assertIsNotNone(state.artifacts)
        self.assertEqual(len(list(self.out.iterdir())), 4)
        self.assertIn("Artefactos generados", out)

    def test_more_testers_than_cases_reports_error(self):
        state = self.loaded_state()
        state.tester_names = ["a", "b", "c", "d", "e"]  # 5 testers, 4 casos
        out = run(cli._generate_artifacts, state)
        self.assertIn("no puede ser mayor", out)
        self.assertIsNone(state.assignments)

    def test_write_error_is_reported_not_raised(self):
        state = self.loaded_state()
        state.tester_names = ["Ana", "Beto"]
        with mock.patch.object(ArtifactManager, "generate", side_effect=OSError("disco lleno")):
            out = run(cli._generate_artifacts, state)
        self.assertIn("No se pudieron guardar", out)
        self.assertIn("disco lleno", out)
        self.assertIsNone(state.artifacts)


class SummaryTests(MenuTestCase):
    def test_without_data(self):
        self.assertIn("No hay datos", run(cli._show_summary, cli.CliState()))

    def test_before_distribution(self):
        out = run(cli._show_summary, self.loaded_state())
        self.assertIn("Total casos     : 4", out)
        self.assertIn("Aun no se genero", out)

    def test_with_distribution(self):
        state = self.loaded_state()
        state.tester_names = ["Ana", "Beto"]
        run(cli._generate_artifacts, state)
        out = run(cli._show_summary, state)
        self.assertIn("- Ana: 2 casos (primero: TC0, ultimo: TC1)", out)
        self.assertIn("- Beto: 2 casos", out)


class MainLoopTests(MenuTestCase):
    def run_main(self, inputs):
        buf = io.StringIO()
        with mock.patch("builtins.input", side_effect=list(inputs)), \
                mock.patch.object(sys, "argv", ["main.py"]), \
                contextlib.redirect_stdout(buf):
            cli.main()
        return buf.getvalue()

    def test_exit_immediately(self):
        self.assertIn("Saliendo", self.run_main(["5"]))

    def test_invalid_option_then_exit(self):
        out = self.run_main(["9", "5"])
        self.assertIn("Opcion invalida", out)
        self.assertIn("Saliendo", out)

    def test_full_interactive_flow_generates_files(self):
        out = self.run_main([
            "1", str(self.json), str(self.proto),   # cargar
            "2", "2", "Ana", "Beto",                # configurar testers
            "3",                                    # generar
            "4",                                    # resumen
            "5",
        ])
        self.assertIn("Artefactos generados", out)
        self.assertEqual(len(list(self.out.iterdir())), 4)
        self.assertIn("Ana: 2 casos", out)

    def test_generate_before_loading_does_not_crash(self):
        out = self.run_main(["3", "5"])
        self.assertIn("Primero debes cargar", out)


if __name__ == "__main__":
    unittest.main()
