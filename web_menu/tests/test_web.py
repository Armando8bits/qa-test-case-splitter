"""Tests de la versión web. Ejecutar:  python -m unittest discover -s web_menu/tests -v"""
from __future__ import annotations

import base64
import http.client
import io
import json
import re
import sys
import threading
import unittest
import zipfile
from http.server import ThreadingHTTPServer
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
from qa_cli import QaArtifactError  # noqa: E402


def make_doc(n_cases: int = 5) -> str:
    return json.dumps({
        "metadata": {
            "sp_objetivo": "SP_X", "base_datos": "DB", "base_url": "http://h",
            "endpoint": "/e", "grpc_host": "h:50051", "grpc_service_method": "a.B/C",
            "total_grupos": 2,
        },
        "casos_prueba": [{"id": f"TC{i}", "nombre": f"caso {i}", "grupo": "G"} for i in range(n_cases)],
    })


def payload(testers=("Ana", "Beto"), n_cases: int = 5, **extra) -> dict:
    return {"json_text": make_doc(n_cases), "proto_name": "x.proto", "testers": list(testers), **extra}


class ApiLogicTests(unittest.TestCase):
    def test_parse_returns_summary(self):
        s = web.api_parse(payload())
        self.assertEqual(s["total_casos"], 5)
        self.assertEqual(s["sp_objetivo"], "SP_X")
        self.assertEqual(s["proto_filename"], "x.proto")

    def test_parse_rejects_missing_fields(self):
        for bad in ({}, {"json_text": make_doc()}, {"json_text": make_doc(), "proto_name": ""},
                    {"json_text": 5, "proto_name": "x.proto"}):
            with self.subTest(bad=bad), self.assertRaises(QaArtifactError):
                web.api_parse(bad)

    def test_parse_rejects_invalid_json(self):
        with self.assertRaises(QaArtifactError):
            web.api_parse({"json_text": "{", "proto_name": "x.proto"})

    def test_parse_rejects_empty_and_missing_sections(self):
        for text in ("   ", json.dumps({"casos_prueba": [{"id": 1, "nombre": "a"}]}),
                     json.dumps({"metadata": {}, "casos_prueba": []})):
            with self.subTest(text=text), self.assertRaises(QaArtifactError):
                web.api_parse({"json_text": text, "proto_name": "x.proto"})

    def test_generate_distribution_is_sequential_and_balanced(self):
        r = web.api_generate(payload())
        self.assertEqual(
            [(a["tester"], a["casos"], a["primero"], a["ultimo"]) for a in r["assignments"]],
            [("Ana", 3, "TC0", "TC2"), ("Beto", 2, "TC3", "TC4")],
        )

    def test_generate_returns_four_valid_files(self):
        files = {f["name"]: base64.b64decode(f["data"]) for f in web.api_generate(payload())["files"]}
        self.assertEqual(set(files), {
            "postman_collection.json", "distribucion_ejecucion_por_tester.zip",
            "comandos_grpcurl_por_tester.zip", "casos_detallados_por_tester.zip",
        })
        json.loads(files["postman_collection.json"])
        expected = {  # TXT y grpcurl: 1 archivo por tester; detallados: 1 por caso
            "distribucion_ejecucion_por_tester.zip": 2,
            "comandos_grpcurl_por_tester.zip": 2,
            "casos_detallados_por_tester.zip": 5,
        }
        for name, count in expected.items():
            self.assertEqual(len(zipfile.ZipFile(io.BytesIO(files[name])).namelist()), count, name)

    def test_generate_requires_at_least_two_testers(self):
        with self.assertRaisesRegex(QaArtifactError, "al menos 2"):
            web.api_generate(payload(testers=["Solo"]))

    def test_generate_minimum_two_testers_works(self):
        r = web.api_generate(payload(testers=["Ana", "Beto"], n_cases=2))
        self.assertEqual([a["casos"] for a in r["assignments"]], [1, 1])

    def test_generate_single_case_cannot_be_split(self):
        with self.assertRaises(QaArtifactError):
            web.api_generate(payload(testers=["Ana", "Beto"], n_cases=1))

    def test_generate_rejects_bad_testers(self):
        for testers in ([], ["Solo"], ["Ana", ""], ["Ana", "   "], ["Ana", "x" * 41]):
            with self.subTest(testers=testers), self.assertRaises(QaArtifactError):
                web.api_generate(payload(testers=testers))

    def test_generate_more_testers_than_cases_fails(self):
        with self.assertRaises(QaArtifactError):
            web.api_generate(payload(testers=["a", "b", "c"], n_cases=2))

    def test_generate_leaves_no_files_in_cwd(self):
        before = set(Path.cwd().glob("*.zip")) | set(Path.cwd().glob("postman_collection.json"))
        web.api_generate(payload())
        after = set(Path.cwd().glob("*.zip")) | set(Path.cwd().glob("postman_collection.json"))
        self.assertEqual(before, after)

    def test_unicode_tester_names(self):
        r = web.api_generate(payload(testers=["José", "Ñandú"]))
        self.assertEqual([a["tester"] for a in r["assignments"]], ["José", "Ñandú"])


class ValidateTests(unittest.TestCase):
    def test_validate_accepts_same_input_as_generate(self):
        self.assertEqual(web.api_validate(payload(testers=["Ana", "Beto"])), {"warnings": []})

    def test_validate_reports_renamed_duplicates_as_warning(self):
        r = web.api_validate(payload(testers=["Ana", "Ana"]))
        self.assertTrue(r["warnings"])

    def test_validate_rejects_what_generate_rejects(self):
        for testers in (["Solo"], ["Ana", ""], ["Ana", "x" * 41]):
            with self.subTest(testers=testers):
                with self.assertRaises(QaArtifactError):
                    web.api_validate(payload(testers=testers))
                with self.assertRaises(QaArtifactError):
                    web.api_generate(payload(testers=testers))

    def test_validate_writes_no_files(self):
        before = set(Path.cwd().iterdir())
        web.api_validate(payload())
        self.assertEqual(set(Path.cwd().iterdir()), before)


class ErrorPathTests(unittest.TestCase):
    def test_testers_must_be_a_list(self):
        for bad in ("Ana,Beto", 5, {"a": 1}):
            doc = {"json_text": make_doc(), "proto_name": "x.proto", "testers": bad}
            with self.subTest(bad=bad), self.assertRaises(QaArtifactError):
                web.api_generate(doc)
            with self.subTest(bad=bad), self.assertRaises(QaArtifactError):
                web.api_validate(doc)

    def test_missing_fields_rejected_by_generate_and_validate(self):
        for fn in (web.api_generate, web.api_validate):
            with self.subTest(fn=fn.__name__), self.assertRaises(QaArtifactError):
                fn({"json_text": make_doc(), "testers": ["Ana", "Beto"]})  # sin proto_name

    def test_non_string_tester_names_are_coerced_not_crashing(self):
        r = web.api_validate(payload(testers=[1, 2]))
        self.assertEqual(r["warnings"], [])


class UnexpectedErrorHttpTests(unittest.TestCase):
    """Un fallo interno no esperado debe responder 500 con el detalle, no cerrar el servidor."""

    def test_internal_exception_returns_500(self):
        import unittest.mock as mock
        server = web._Server(("127.0.0.1", 0), web.Handler)
        threading.Thread(target=server.serve_forever, daemon=True).start()
        self.addCleanup(lambda: (server.shutdown(), server.server_close()))
        port = server.server_address[1]
        conn = http.client.HTTPConnection("127.0.0.1", port, timeout=5)
        body = json.dumps(payload()).encode("utf-8")
        with mock.patch.object(web, "api_parse", side_effect=RuntimeError("fallo interno")):
            conn.request("POST", "/api/parse", body=body,
                         headers={"Content-Type": "application/json", "Host": f"127.0.0.1:{port}"})
            resp = conn.getresponse()
            data = json.loads(resp.read().decode("utf-8"))
        self.assertEqual(resp.status, 500)
        self.assertIn("fallo interno", data["error"])


def log_text() -> str:
    path = Path(os.environ["QA_LOG_FILE"])
    return path.read_text(encoding="utf-8") if path.exists() else ""


class WebLogTests(unittest.TestCase):
    """Cada petición deja rastro en el log: recibida, y después correcta, rechazada o fallida con traza."""

    def setUp(self):
        self.server = web._Server(("127.0.0.1", 0), web.Handler)
        self.port = self.server.server_address[1]
        threading.Thread(target=self.server.serve_forever, daemon=True).start()
        self.addCleanup(lambda: (self.server.shutdown(), self.server.server_close()))

    def post(self, path, body):
        conn = http.client.HTTPConnection("127.0.0.1", self.port, timeout=5)
        conn.request("POST", path, body=json.dumps(body).encode("utf-8"),
                     headers={"Content-Type": "application/json", "Host": f"127.0.0.1:{self.port}"})
        resp = conn.getresponse()
        return resp.status, json.loads(resp.read().decode("utf-8"))

    def test_successful_request_logs_received_then_correct(self):
        before = len(log_text())
        status, _ = self.post("/api/validate", payload(testers=["LogWeb1", "LogWeb2"]))
        self.assertEqual(status, 200)
        new = log_text()[before:]
        self.assertIn("/api/validate recibido", new)
        self.assertIn("/api/validate correcto", new)
        self.assertLess(new.index("recibido"), new.index("correcto"))

    def test_validation_rejection_logs_warning_with_reason(self):
        before = len(log_text())
        status, _ = self.post("/api/validate", payload(testers=["SoloUno"]))
        self.assertEqual(status, 422)
        new = log_text()[before:]
        self.assertIn("WARNING", new)
        self.assertIn("/api/validate rechazado por validacion", new)
        self.assertIn("al menos 2 testers", new)

    def test_unexpected_error_logs_traceback_with_request_id(self):
        import unittest.mock as mock
        before = len(log_text())
        with mock.patch.object(web, "api_parse", side_effect=RuntimeError("fallo interno")):
            status, data = self.post("/api/parse", payload())
        self.assertEqual(status, 500)
        new = log_text()[before:]
        self.assertIn("ERROR", new)
        self.assertIn("/api/parse fallo inesperado", new)
        self.assertIn("Traceback", new)
        self.assertIn("RuntimeError: fallo interno", new)
        # el identificador de la petición aparece en el recibido y en el fallo
        req_id = re.search(r"\[([0-9a-f]{6})\] /api/parse recibido", new).group(1)
        self.assertIn(f"[{req_id}] /api/parse fallo inesperado", new)

    def test_malformed_body_is_logged(self):
        before = len(log_text())
        conn = http.client.HTTPConnection("127.0.0.1", self.port, timeout=5)
        conn.request("POST", "/api/parse", body=b"no es json",
                     headers={"Content-Type": "application/json", "Host": f"127.0.0.1:{self.port}"})
        self.assertEqual(conn.getresponse().status, 400)
        self.assertIn("no es un objeto JSON", log_text()[before:])


class HttpServerTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.server = ThreadingHTTPServer(("127.0.0.1", 0), web.Handler)  # puerto libre aleatorio
        cls.port = cls.server.server_address[1]
        cls.thread = threading.Thread(target=cls.server.serve_forever, daemon=True)
        cls.thread.start()

    @classmethod
    def tearDownClass(cls):
        cls.server.shutdown()
        cls.server.server_close()

    def request(self, method, path, body=None, headers=None, raw=None):
        conn = http.client.HTTPConnection("127.0.0.1", self.port, timeout=10)
        data = raw if raw is not None else (json.dumps(body).encode() if body is not None else None)
        h = {"Content-Type": "application/json", **(headers or {})}
        conn.request(method, path, body=data, headers=h)
        res = conn.getresponse()
        content = res.read()
        conn.close()
        return res.status, res.getheader("Content-Type"), content

    def test_static_files_served_with_types(self):
        for path, ctype in (("/", "text/html"), ("/style.css", "text/css"), ("/app.js", "javascript")):
            with self.subTest(path=path):
                status, ct, body = self.request("GET", path)
                self.assertEqual(status, 200)
                self.assertIn(ctype, ct)
                self.assertTrue(body)

    def test_unknown_path_404_and_traversal_blocked(self):
        for path in ("/nope.txt", "/../main.py", "/..%2fmain.py", "/%2e%2e/main.py"):
            with self.subTest(path=path):
                self.assertEqual(self.request("GET", path)[0], 404)

    def test_parse_and_generate_over_http(self):
        status, _, body = self.request("POST", "/api/parse", payload())
        self.assertEqual((status, json.loads(body)["total_casos"]), (200, 5))
        status, _, body = self.request("POST", "/api/generate", payload())
        self.assertEqual((status, len(json.loads(body)["files"])), (200, 4))

    def test_domain_errors_are_422_with_message(self):
        status, _, body = self.request("POST", "/api/parse", {"json_text": "{", "proto_name": "x"})
        self.assertEqual(status, 422)
        self.assertIn("JSON invalido", json.loads(body)["error"])

    def test_malformed_requests_are_400(self):
        self.assertEqual(self.request("POST", "/api/parse", raw=b"no es json")[0], 400)
        self.assertEqual(self.request("POST", "/api/parse", raw=b"[1,2]")[0], 400)
        self.assertEqual(self.request("POST", "/api/parse", raw=b"")[0], 400)
        self.assertEqual(self.request("POST", "/api/parse", raw=b"\xff\xfe")[0], 400)

    def test_unknown_post_route_404(self):
        self.assertEqual(self.request("POST", "/api/otra", {})[0], 404)

    def test_foreign_origin_and_host_rejected(self):
        self.assertEqual(self.request("POST", "/api/parse", payload(), {"Origin": "http://evil.com"})[0], 403)
        self.assertEqual(self.request("GET", "/", headers={"Host": "evil.com"})[0], 403)
        self.assertEqual(self.request("POST", "/api/parse", payload(), {"Host": "evil.com:80"})[0], 403)

    def test_local_origin_accepted(self):
        origin = f"http://127.0.0.1:{self.port}"
        self.assertEqual(self.request("POST", "/api/parse", payload(), {"Origin": origin})[0], 200)

    def test_shutdown_stops_server(self):
        server = web._Server(("127.0.0.1", 0), web.Handler)
        port = server.server_address[1]
        t = threading.Thread(target=server.serve_forever, daemon=True)
        t.start()
        conn = http.client.HTTPConnection("127.0.0.1", port, timeout=10)
        conn.request("POST", "/api/shutdown", body=b"{}", headers={"Content-Type": "application/json"})
        self.assertEqual(conn.getresponse().status, 200)
        conn.close()
        t.join(timeout=5)
        self.assertFalse(t.is_alive())
        server.server_close()


class PortBindingTests(unittest.TestCase):
    def test_default_port_is_uncommon(self):
        self.assertGreater(web.DEFAULT_PORT, 10000)

    def test_bind_skips_busy_port(self):
        first = web._bind(web.DEFAULT_PORT + 1000)
        try:
            second = web._bind(first.server_address[1])
            try:
                self.assertEqual(second.server_address[1], first.server_address[1] + 1)
            finally:
                second.server_close()
        finally:
            first.server_close()


if __name__ == "__main__":
    unittest.main()
