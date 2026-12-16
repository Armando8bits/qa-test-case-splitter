"""Pruebas del CLI (modo por parámetros). Ejecutar:  python -m unittest discover -s cli_menu/tests -v"""
from __future__ import annotations

import contextlib
import io
import json
import subprocess
import sys
import tempfile
import unittest
import zipfile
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
import main as cli  # noqa: E402
from qa_cli import ArtifactManager  # noqa: E402

GENERATED = [
    ArtifactManager.POSTMAN_FILENAME,
    ArtifactManager.TXT_ZIP_FILENAME,
    ArtifactManager.GRPCURL_ZIP_FILENAME,
    ArtifactManager.DETAILED_TXT_ZIP_FILENAME,
]


def make_doc(n_cases: int = 6) -> str:
    return json.dumps({
        "metadata": {
            "sp_objetivo": "SP_X", "base_datos": "DB", "base_url": "http://h",
            "endpoint": "/e", "grpc_host": "h:50051", "grpc_service_method": "a.B/C",
            "total_grupos": 2,
        },
        "casos_prueba": [{"id": f"TC{i}", "nombre": f"caso {i}", "grupo": "G" if i % 2 else "H"}
                         for i in range(n_cases)],
    }, ensure_ascii=False)


class BatchFixture:  # mixin: sin pruebas propias
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        root = Path(self.tmp.name)
        self.json = root / "casos.json"
        self.json.write_text(make_doc(), encoding="utf-8")
        self.proto = root / "servicio.proto"
        self.proto.write_text('syntax = "proto3";\n', encoding="utf-8")
        self.out = root / "salida"

    def tearDown(self):
        self.tmp.cleanup()

    def run_batch(self, json_path=None, proto_path=None, testers="Ana,Beto"):
        buf = io.StringIO()
        with contextlib.redirect_stdout(buf):
            code = cli._run_batch_mode(
                str(json_path or self.json), str(proto_path or self.proto), testers, self.out)
        return code, buf.getvalue()

class BatchModeTests(BatchFixture, unittest.TestCase):
    """Modo por parámetros: caso correcto y errores de archivo / testers."""

    def test_success_writes_all_four_artifacts_to_output_dir(self):
        code, out = self.run_batch()
        self.assertEqual(code, 0, out)
        self.assertEqual(sorted(p.name for p in self.out.iterdir()), sorted(GENERATED))
        self.assertIn(str(self.out), out)

    def test_postman_is_valid_json(self):
        self.run_batch()
        json.loads((self.out / ArtifactManager.POSTMAN_FILENAME).read_text(encoding="utf-8"))

    def test_distribution_zip_has_one_entry_per_tester(self):
        self.run_batch(testers="Ana,Beto,Carlos")
        with zipfile.ZipFile(self.out / ArtifactManager.TXT_ZIP_FILENAME) as z:
            names = " ".join(z.namelist())
        for tester in ("Ana", "Beto", "Carlos"):
            self.assertIn(tester, names)

    def test_missing_json_fails_without_writing(self):
        code, out = self.run_batch(json_path=self.tmp.name + "/no_existe.json")
        self.assertEqual(code, 1)
        self.assertIn("JSON no existe", out)
        self.assertFalse(self.out.exists())

    def test_missing_proto_fails(self):
        code, out = self.run_batch(proto_path=self.tmp.name + "/no_existe.proto")
        self.assertEqual(code, 1)
        self.assertIn("proto no existe", out)

    def test_invalid_json_fails(self):
        self.json.write_text("{ no es json", encoding="utf-8")
        code, out = self.run_batch()
        self.assertEqual(code, 1)
        self.assertIn("ERROR", out)
        self.assertFalse(self.out.exists())

    def test_non_utf8_json_fails(self):
        self.json.write_bytes(b"\xff\xfe\x00 no utf-8")
        code, out = self.run_batch()
        self.assertEqual(code, 1)
        self.assertIn("UTF-8", out)

    def test_empty_testers_fail(self):
        code, out = self.run_batch(testers=" , ")
        self.assertEqual(code, 1)
        self.assertIn("testers", out.lower())

    def test_single_tester_fails(self):
        code, out = self.run_batch(testers="Solo")
        self.assertEqual(code, 1)
        self.assertIn("al menos", out)
        self.assertFalse(self.out.exists())

    def test_duplicate_names_are_numbered_with_warning(self):
        code, out = self.run_batch(testers="Ana,Ana")
        self.assertEqual(code, 0, out)
        self.assertIn("AVISO", out)
        self.assertIn("Ana 1", out)
        self.assertIn("Ana 2", out)

    def test_over_long_name_fails(self):
        code, out = self.run_batch(testers="Ana," + "x" * (cli.MAX_NAME_LENGTH + 1))
        self.assertEqual(code, 1)
        self.assertIn("caracteres", out)


class BatchErrorPathTests(BatchFixture, unittest.TestCase):
    """Errores del modo por parámetros que no dependen de un archivo malo."""

    def test_write_error_returns_one_with_message(self):
        from unittest import mock
        with mock.patch.object(ArtifactManager, "generate", side_effect=OSError("disco lleno")):
            code, out = self.run_batch()
        self.assertEqual(code, 1)
        self.assertIn("No se pudieron guardar", out)
        self.assertIn("disco lleno", out)

    def test_more_testers_than_cases_returns_one(self):
        code, out = self.run_batch(testers=",".join(f"T{i}" for i in range(7)))  # 7 testers, 6 casos
        self.assertEqual(code, 1)
        self.assertIn("no puede ser mayor", out)
        self.assertFalse(self.out.exists())

    def test_empty_json_file_returns_one(self):
        self.json.write_text("   ", encoding="utf-8")
        code, out = self.run_batch()
        self.assertEqual(code, 1)
        self.assertIn("vacio", out)

    def test_missing_metadata_returns_one(self):
        self.json.write_text('{"casos_prueba": [{"id": "T", "nombre": "n"}]}', encoding="utf-8")
        code, out = self.run_batch()
        self.assertEqual(code, 1)
        self.assertIn("metadata", out)


class ArgumentTests(unittest.TestCase):
    def test_salida_is_optional_and_defaults_to_none(self):
        args = cli._build_parser().parse_args([])
        self.assertIsNone(args.output_dir)

    def test_salida_is_parsed(self):
        args = cli._build_parser().parse_args(["--salida", "C:/x"])
        self.assertEqual(args.output_dir, "C:/x")


class ProgramExitCodeTests(unittest.TestCase):
    """Ejecuta el programa real: comprueba códigos de salida y --salida de extremo a extremo."""

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        root = Path(self.tmp.name)
        self.json = root / "casos.json"
        self.json.write_text(make_doc(), encoding="utf-8")
        self.proto = root / "servicio.proto"
        self.proto.write_text('syntax = "proto3";\n', encoding="utf-8")
        self.out = root / "salida"

    def tearDown(self):
        self.tmp.cleanup()

    def run_cli(self, *args):
        return subprocess.run([sys.executable, str(CLI_DIR / "main.py"), *args],
                              capture_output=True, text=True, encoding="utf-8", timeout=120)

    def test_full_run_exits_zero_and_writes_to_salida(self):
        r = self.run_cli("--json", str(self.json), "--proto", str(self.proto),
                         "--testers", "Ana,Beto", "--salida", str(self.out))
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertEqual(sorted(p.name for p in self.out.iterdir()), sorted(GENERATED))

    def test_only_json_is_a_usage_error(self):
        r = self.run_cli("--json", str(self.json))
        self.assertEqual(r.returncode, 2)
        self.assertIn("--proto", r.stderr + r.stdout)

    def test_batch_error_exits_one(self):
        r = self.run_cli("--json", str(self.json), "--proto", str(self.proto),
                         "--testers", "Solo", "--salida", str(self.out))
        self.assertEqual(r.returncode, 1)


if __name__ == "__main__":
    unittest.main()
