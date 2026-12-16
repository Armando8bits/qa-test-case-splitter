"""Tests de la regla de nombres de testers (compartida por CLI y web)."""
from __future__ import annotations

import base64
import io
import json
import sys
import unittest
import warnings
import zipfile
from pathlib import Path

import atexit
import os
import shutil
import tempfile
if "QA_LOG_FILE" not in os.environ:  # los logs de las pruebas van a una carpeta temporal, no a logs/
    _log_dir = tempfile.mkdtemp(prefix="qa_tests_")
    os.environ["QA_LOG_FILE"] = os.path.join(_log_dir, "test.log")
    atexit.register(shutil.rmtree, _log_dir, True)
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import main as web  # noqa: E402
from qa_cli import MAX_NAME_LENGTH, QaArtifactError, TesterAssigner, resolve_names  # noqa: E402


def names_of(*names):
    return resolve_names(list(names)).names


def payload(testers, n_cases=6):
    doc = {
        "metadata": {"sp_objetivo": "S", "base_datos": "D", "base_url": "http://h", "endpoint": "/e",
                     "grpc_host": "h:1", "grpc_service_method": "a.B/C"},
        "casos_prueba": [{"id": f"T{i}", "nombre": f"c{i}"} for i in range(n_cases)],
    }
    return {"json_text": json.dumps(doc), "proto_name": "x.proto", "testers": testers}


class ResolveNamesTests(unittest.TestCase):
    def test_unique_names_untouched_and_no_warnings(self):
        r = resolve_names(["Ana", "Beto", "Carla"])
        self.assertEqual(r.names, ["Ana", "Beto", "Carla"])
        self.assertEqual(r.warnings, [])

    def test_identical_names_are_numbered(self):
        r = resolve_names(["Ana", "Ana", "Beto"])
        self.assertEqual(r.names, ["Ana 1", "Ana 2", "Beto"])
        self.assertEqual(len(r.warnings), 1)
        self.assertIn("Ana", r.warnings[0])
        self.assertIn("Ana 1", r.warnings[0])

    def test_three_identical(self):
        self.assertEqual(names_of("Ana", "Ana", "Ana"), ["Ana 1", "Ana 2", "Ana 3"])

    def test_two_separate_duplicate_groups_give_two_warnings(self):
        r = resolve_names(["Ana", "Beto", "Ana", "Beto"])
        self.assertEqual(r.names, ["Ana 1", "Beto 1", "Ana 2", "Beto 2"])
        self.assertEqual(len(r.warnings), 2)

    def test_names_are_trimmed_so_spaces_do_not_hide_duplicates(self):
        self.assertEqual(names_of("Ana", " Ana "), ["Ana 1", "Ana 2"])

    def test_case_differences_collide_on_windows_so_they_are_numbered(self):
        self.assertEqual(names_of("Ana", "ana"), ["Ana 1", "ana 2"])

    def test_names_that_sanitize_to_same_file_are_numbered(self):
        self.assertEqual(names_of("A/B", "A:B"), ["A/B 1", "A:B 2"])
        self.assertEqual(names_of("Ana?", "Ana*"), ["Ana? 1", "Ana* 2"])

    def test_numbering_skips_a_name_that_already_exists(self):
        r = resolve_names(["Ana", "Ana", "Ana 1"])
        self.assertEqual(len(set(n.casefold() for n in r.names)), 3)
        self.assertIn("Ana 1", r.names)          # el tester que ya se llamaba así no cambia
        self.assertEqual(r.names[2], "Ana 1")

    def test_resolution_is_idempotent(self):
        once = resolve_names(["Ana", "Ana"]).names
        again = resolve_names(once)
        self.assertEqual(again.names, once)
        self.assertEqual(again.warnings, [])

    def test_max_length_accepted_and_exceeded(self):
        resolve_names(["x" * MAX_NAME_LENGTH, "y"])
        with self.assertRaisesRegex(QaArtifactError, "máximo"):
            resolve_names(["x" * (MAX_NAME_LENGTH + 1), "y"])

    def test_numbered_duplicates_of_max_length_name_stay_within_limit(self):
        long_name = "x" * MAX_NAME_LENGTH
        r = resolve_names([long_name, long_name, long_name])
        self.assertTrue(all(len(n) <= MAX_NAME_LENGTH for n in r.names))
        self.assertEqual(len(set(r.names)), 3)

    def test_length_counts_after_trim(self):
        resolve_names(["x" * MAX_NAME_LENGTH + "   ", "y"])

    def test_still_requires_valid_names_and_count(self):
        for bad in ([], ["Solo"], ["Ana", ""], ["Ana", "  "]):
            with self.subTest(bad=bad), self.assertRaises(QaArtifactError):
                resolve_names(bad)

    def test_assigner_never_produces_duplicate_names(self):
        parsed = web.JsonParser().parse(payload(["a", "b"], 6)["json_text"], "x.proto")
        a = TesterAssigner().assign(parsed.test_cases, ["Ana", "Ana", "ana"])
        self.assertEqual([x.tester_name for x in a], ["Ana 1", "Ana 2", "ana 3"])
        self.assertEqual([len(x.test_cases) for x in a], [2, 2, 2])


class WebDuplicateTests(unittest.TestCase):
    def test_api_returns_warning_and_renamed_testers(self):
        r = web.api_generate(payload(["Ana", "Ana", "Beto"]))
        self.assertEqual([a["tester"] for a in r["assignments"]], ["Ana 1", "Ana 2", "Beto"])
        self.assertEqual(len(r["warnings"]), 1)

    def test_api_no_warning_when_names_unique(self):
        self.assertEqual(web.api_generate(payload(["Ana", "Beto"]))["warnings"], [])

    def test_zip_has_no_duplicate_entries_and_nobody_loses_cases(self):
        r = web.api_generate(payload(["A/B", "A:B", "Ana", "ana"], n_cases=8))
        files = {f["name"]: base64.b64decode(f["data"]) for f in r["files"]}
        for name in ("distribucion_ejecucion_por_tester.zip", "comandos_grpcurl_por_tester.zip",
                     "casos_detallados_por_tester.zip"):
            with warnings.catch_warnings():
                warnings.simplefilter("error")      # zipfile avisa ("Duplicate name") si hay colisión
                entries = zipfile.ZipFile(io.BytesIO(files[name])).namelist()
            self.assertEqual(len(entries), len({e.casefold() for e in entries}), name)
        txt = zipfile.ZipFile(io.BytesIO(files["distribucion_ejecucion_por_tester.zip"]))
        self.assertEqual(len(txt.namelist()), 4)
        self.assertEqual(sum(a["casos"] for a in r["assignments"]), 8)

    def test_postman_uses_final_names(self):
        r = web.api_generate(payload(["Ana", "Ana"]))
        files = {f["name"]: base64.b64decode(f["data"]) for f in r["files"]}
        folders = [i["name"] for i in json.loads(files["postman_collection.json"])["item"]]
        self.assertEqual(folders, ["Ana 1", "Ana 2"])


if __name__ == "__main__":
    unittest.main()
