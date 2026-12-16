"""Pruebas del contenido de los generadores (Postman, grpcurl, TXT). Ejecutar:  python -m unittest discover -s cli_menu/tests -v"""
from __future__ import annotations

import io
import json
import re
import sys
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
from qa_cli import ArtifactManager, TesterAssigner  # noqa: E402
from qa_cli.detailed_txt_builder import DetailedTxtBuilder  # noqa: E402
from qa_cli.grpcurl_builder import GrpcurlCommandBuilder  # noqa: E402
from qa_cli.models import Metadata, TestCase  # noqa: E402
from qa_cli.postman_builder import PostmanCollectionBuilder  # noqa: E402
from qa_cli.txt_builder import TxtReportBuilder  # noqa: E402

META = Metadata(
    sp_objetivo="SP_X", base_datos="DB", base_url="http://h/",
    endpoint="/api/e", grpc_host="h:50051", grpc_service_method="a.B/C",
    proto_filename="x.proto",
)


def make_cases(n: int) -> list[TestCase]:
    return [
        TestCase(
            id=f"TC{i:02d}", nombre=f"caso {i}", grupo="G1" if i % 2 else "G2", severidad="ALTA",
            descripcion_escenario="", payload_rest={"campo": i, "nulo": None},
            resultado_esperado={}, grpc_output={"ok": True},
            precondiciones_sql=["PRE_SQL"] if i == 0 else [],
            postcondiciones_sql=["POST_SQL"] if i == 0 else [],
            sp_exec_sql=f"exec SP_X {i}",
        )
        for i in range(n)
    ]


def assign(n_cases: int, testers: list[str]):
    cases = make_cases(n_cases)
    return cases, TesterAssigner().assign(cases, testers)


def read_zip(data: bytes) -> dict[str, str]:
    with zipfile.ZipFile(io.BytesIO(data)) as z:
        return {name: z.read(name).decode("utf-8") for name in z.namelist()}


class DistributionTxtTests(unittest.TestCase):
    def setUp(self):
        self.cases, self.assignments = assign(7, ["Ana", "Beto", "Carlos"])
        self.files = read_zip(TxtReportBuilder().build(self.assignments))

    def case_ids(self, content: str) -> list[str]:
        return re.findall(r"^CASO: (TC\d+) - ", content, flags=re.M)

    def test_one_file_per_tester(self):
        self.assertEqual(sorted(self.files), ["Ana.txt", "Beto.txt", "Carlos.txt"])

    def test_split_is_sequential_and_balanced(self):
        sizes = {name: len(self.case_ids(c)) for name, c in self.files.items()}
        self.assertEqual(sizes, {"Ana.txt": 3, "Beto.txt": 2, "Carlos.txt": 2})

    def test_every_case_assigned_exactly_once_in_order(self):
        all_ids = []
        for name in ("Ana.txt", "Beto.txt", "Carlos.txt"):
            all_ids += self.case_ids(self.files[name])
        self.assertEqual(all_ids, [c.id for c in self.cases])
        self.assertEqual(len(set(all_ids)), len(self.cases))

    def test_header_total_matches_assigned_cases(self):
        for name, content in self.files.items():
            n = len(self.case_ids(content))
            self.assertIn(f"Total de casos asignados: {n}", content)

    def test_preconditions_and_postconditions_rendered_or_na(self):
        ana = self.files["Ana.txt"]
        self.assertIn("PRE_SQL", ana)
        self.assertIn("POST_SQL", ana)
        self.assertIn("exec SP_X 0", ana)
        beto = self.files["Beto.txt"]
        self.assertIn("N/A", beto)  # casos sin precondiciones/postcondiciones

    def test_unsafe_tester_name_is_sanitized_in_filename(self):
        _, assignments = assign(4, ["A/B", "C:D"])
        names = read_zip(TxtReportBuilder().build(assignments))
        self.assertEqual(sorted(names), ["A_B.txt", "C_D.txt"])


class PostmanTests(unittest.TestCase):
    def setUp(self):
        self.cases, self.assignments = assign(5, ["Ana", "Beto"])
        self.col = PostmanCollectionBuilder().build(META, self.assignments)

    def test_collection_info(self):
        self.assertEqual(self.col["info"]["name"], "REST - SP_X")
        self.assertIn("schema", self.col["info"])

    def test_one_folder_per_tester_with_its_cases(self):
        folders = self.col["item"]
        self.assertEqual([f["name"] for f in folders], ["Ana", "Beto"])
        self.assertEqual([len(f["item"]) for f in folders], [3, 2])

    def test_request_url_method_and_body(self):
        req = self.col["item"][0]["item"][0]["request"]
        self.assertEqual(req["method"], "POST")
        self.assertEqual(req["url"]["raw"], "http://h/api/e")
        self.assertEqual(req["url"]["path"], ["api", "e"])
        self.assertEqual(json.loads(req["body"]["raw"])["campo"], 0)

    def test_item_name_and_description(self):
        item = self.col["item"][1]["item"][0]
        self.assertEqual(item["name"], "TC03 - caso 3")
        self.assertEqual(item["request"]["description"], "Grupo: G1 | Severidad: ALTA")


class GrpcurlTests(unittest.TestCase):
    def setUp(self):
        self.cases, self.assignments = assign(4, ["Ana", "Beto"])
        self.files = read_zip(GrpcurlCommandBuilder().build(META, self.assignments))

    def command_lines(self, content: str) -> list[str]:
        return [l for l in content.splitlines() if l.startswith("grpcurl ")]

    def test_one_file_per_tester_folder(self):
        self.assertEqual(sorted(self.files), ["Ana/comandos_grpcurl.txt", "Beto/comandos_grpcurl.txt"])

    def test_one_command_per_assigned_case(self):
        self.assertEqual(len(self.command_lines(self.files["Ana/comandos_grpcurl.txt"])), 2)
        self.assertEqual(len(self.command_lines(self.files["Beto/comandos_grpcurl.txt"])), 2)

    def test_command_has_proto_host_and_method(self):
        line = self.command_lines(self.files["Ana/comandos_grpcurl.txt"])[0]
        self.assertIn("-proto x.proto", line)
        self.assertTrue(line.endswith("h:50051 a.B/C"))

    def test_null_fields_removed_from_payload(self):
        line = self.command_lines(self.files["Ana/comandos_grpcurl.txt"])[0]
        data = re.search(r"-d '(.*?)' h:50051", line).group(1)
        self.assertEqual(json.loads(data), {"campo": 0})

    def test_expected_response_listed(self):
        self.assertIn('{"ok": true}', self.files["Ana/comandos_grpcurl.txt"])


class DetailedTxtTests(unittest.TestCase):
    def setUp(self):
        self.cases, self.assignments = assign(4, ["Ana", "Beto"])
        self.files = read_zip(DetailedTxtBuilder().build(META, self.assignments))

    def test_one_file_per_case_inside_tester_folder(self):
        names = sorted(self.files)
        self.assertEqual(len(names), 4)
        self.assertTrue(all(n.startswith(("Ana/", "Beto/")) for n in names))

    def test_case_file_has_rest_and_grpc_sections(self):
        content = next(v for k, v in self.files.items() if "TC00" in k)
        self.assertIn("POST http://h/api/e", content)
        self.assertIn("exec SP_X 0", content)
        self.assertIn("-proto x.proto", content)
        self.assertIn("PRE_SQL", content)


class ArtifactManagerTests(unittest.TestCase):
    def test_generates_every_file_name_declared(self):
        import tempfile
        with tempfile.TemporaryDirectory() as tmp:
            from qa_cli.models import ParsedData
            _, assignments = assign(4, ["Ana", "Beto"])
            ArtifactManager(output_dir=Path(tmp)).generate(
                ParsedData(metadata=META, test_cases=make_cases(4)), assignments)
            names = sorted(p.name for p in Path(tmp).iterdir())
        self.assertEqual(names, sorted([
            ArtifactManager.POSTMAN_FILENAME, ArtifactManager.TXT_ZIP_FILENAME,
            ArtifactManager.GRPCURL_ZIP_FILENAME, ArtifactManager.DETAILED_TXT_ZIP_FILENAME,
        ]))


if __name__ == "__main__":
    unittest.main()
