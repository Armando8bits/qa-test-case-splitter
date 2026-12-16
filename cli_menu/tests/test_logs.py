"""Pruebas del registro de actividad del CLI (logs/ de la raíz, redirigido en pruebas). Ejecutar:  python -m unittest discover -s cli_menu/tests -v"""
from __future__ import annotations

import contextlib
import io
import os
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

import atexit
import shutil
if "QA_LOG_FILE" not in os.environ:  # los logs de las pruebas van a una carpeta temporal, no a logs/
    _log_dir = tempfile.mkdtemp(prefix="qa_tests_")
    os.environ["QA_LOG_FILE"] = os.path.join(_log_dir, "test.log")
    atexit.register(shutil.rmtree, _log_dir, True)

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import main as cli  # noqa: E402
from qa_cli import ArtifactManager  # noqa: E402

sys.path.insert(0, str(Path(__file__).resolve().parent))
from test_cli import make_doc  # noqa: E402


def log_text() -> str:
    path = Path(os.environ["QA_LOG_FILE"])
    return path.read_text(encoding="utf-8") if path.exists() else ""


class CliLogTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        root = Path(self.tmp.name)
        self.json = root / "casos_log.json"
        self.json.write_text(make_doc(), encoding="utf-8")
        self.proto = root / "servicio_log.proto"
        self.proto.write_text('syntax = "proto3";\n', encoding="utf-8")
        self.out = root / "salida"
        self.addCleanup(self.tmp.cleanup)

    def run_batch(self, testers):
        with contextlib.redirect_stdout(io.StringIO()):
            return cli._run_batch_mode(str(self.json), str(self.proto), testers, self.out)

    def test_batch_logs_start_and_result_with_distribution(self):
        before = len(log_text())
        self.assertEqual(self.run_batch("LogAna,LogBeto"), 0)
        new = log_text()[before:]
        self.assertIn("Modo parametros", new)
        self.assertIn("Artefactos generados (parametros)", new)
        self.assertIn("LogAna=3, LogBeto=3", new)
        self.assertIn(str(self.out), new)

    def test_every_line_carries_the_run_id(self):
        self.run_batch("RunA,RunB")
        lines = [l for l in log_text().splitlines() if "Modo parametros" in l or "Artefactos generados" in l]
        self.assertTrue(lines)
        for line in lines:
            self.assertRegex(line, r"\| run=[0-9a-f]{8} \|")

    def test_rejected_testers_log_a_warning(self):
        before = len(log_text())
        self.assertEqual(self.run_batch("SoloUno"), 1)
        new = log_text()[before:]
        self.assertIn("WARNING", new)
        self.assertIn("Testers rechazados", new)

    def test_duplicate_names_log_a_warning(self):
        before = len(log_text())
        self.run_batch("DupX,DupX")
        self.assertIn("WARNING", log_text()[before:])

    def test_write_error_is_logged_as_error(self):
        before = len(log_text())
        with mock.patch.object(ArtifactManager, "generate", side_effect=OSError("sin espacio")):
            self.assertEqual(self.run_batch("WrA,WrB"), 1)
        new = log_text()[before:]
        self.assertIn("ERROR", new)
        self.assertIn("Error de escritura: sin espacio", new)

    def test_interactive_flow_logs_each_step(self):
        before = len(log_text())
        buf = io.StringIO()
        inputs = [
            "1", str(self.json), str(self.proto),       # cargar
            "2", "2", "IntA", "IntB",                   # testers
            "3", "5",                                   # generar y salir
        ]
        with mock.patch("builtins.input", side_effect=inputs), \
                mock.patch.object(cli, "OUTPUT_DIR", self.out), \
                mock.patch.object(sys, "argv", ["main.py"]), \
                contextlib.redirect_stdout(buf):
            cli.main()
        new = log_text()[before:]
        self.assertIn("JSON cargado: casos_log.json (6 casos)", new)
        self.assertIn("Testers configurados (2): IntA, IntB", new)
        self.assertIn("Artefactos generados (interactivo)", new)
        self.assertIn("Sesion interactiva finalizada", new)
        self.assertLess(new.index("JSON cargado"), new.index("Artefactos generados"))


if __name__ == "__main__":
    unittest.main()
