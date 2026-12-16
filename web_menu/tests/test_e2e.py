"""Pruebas de la interfaz web en Chrome real (opcionales).

Requiere: pip install playwright   y Google Chrome instalado.
Si falta alguno, el módulo se omite sin fallar.

Ejecutar:  python -m unittest discover -s web_menu/tests -v
"""
from __future__ import annotations

import json
import os
import sys
import tempfile
import threading
import unittest
import urllib.request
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


def _omitir(motivo: str):
    """Omite las pruebas de Chrome con un aviso visible; con QA_E2E_OBLIGATORIAS=1 fallan en su lugar."""
    if os.environ.get("QA_E2E_OBLIGATORIAS") == "1":
        raise RuntimeError(f"Pruebas de Chrome obligatorias y no ejecutables: {motivo}")
    print(f"\nAVISO: pruebas de interfaz en Chrome OMITIDAS: {motivo}", file=sys.stderr)
    raise unittest.SkipTest(motivo)


try:
    from playwright.sync_api import expect, sync_playwright
except ImportError as exc:  # pragma: no cover - depende del entorno
    _omitir(f"Playwright no instalado ({exc}). Instala con: pip install playwright")

TMP = tempfile.TemporaryDirectory()
JSON_PATH = Path(TMP.name) / "casos.json"
PROTO_PATH = Path(TMP.name) / "servicio.proto"
JSON_PATH.write_text(json.dumps({
    "metadata": {
        "sp_objetivo": "SP_X", "base_datos": "DB", "base_url": "http://h",
        "endpoint": "/e", "grpc_host": "h:50051", "grpc_service_method": "a.B/C", "total_grupos": 1,
    },
    "casos_prueba": [{"id": f"TC{i}", "nombre": f"caso {i}", "grupo": "G"} for i in range(6)],
}), encoding="utf-8")
PROTO_PATH.write_text('syntax = "proto3";\n', encoding="utf-8")

_pw = None
_browser = None


def setUpModule():
    global _pw, _browser
    try:
        _pw = sync_playwright().start()
        _browser = _pw.chromium.launch(channel="chrome", headless=True)
    except Exception as exc:  # Chrome no instalado, etc.
        _omitir(f"no se pudo abrir Chrome ({exc.__class__.__name__})")


def tearDownModule():
    if _browser:
        _browser.close()
    if _pw:
        _pw.stop()
    TMP.cleanup()


class WebUiTests(unittest.TestCase):
    def setUp(self):
        self.server = web._Server(("127.0.0.1", 0), web.Handler)
        self.base = f"http://127.0.0.1:{self.server.server_address[1]}/"
        threading.Thread(target=self.server.serve_forever, daemon=True).start()
        self.ctx = _browser.new_context(accept_downloads=True)
        self.page = self.ctx.new_page()
        self.errors = []
        self.page.on("pageerror", lambda e: self.errors.append(str(e)))
        self.page.goto(self.base)

    def tearDown(self):
        self.ctx.close()
        try:
            self.server.shutdown()
        except Exception:  # ya apagado en la prueba
            pass
        self.server.server_close()
        self.assertEqual(self.errors, [])

    # --- ayudas ---------------------------------------------------------
    def load_files(self):
        self.page.set_input_files("#json", str(JSON_PATH))
        self.page.set_input_files("#proto", str(PROTO_PATH))
        expect(self.page.locator("#testers")).to_be_visible(timeout=60000)

    def generate(self):
        self.page.click("#generate")
        expect(self.page.locator("#result")).to_be_visible(timeout=60000)

    def visible(self, selector):
        loc = self.page.locator(selector)
        return loc.count() > 0 and loc.is_visible()

    def open_testers(self):
        self.page.evaluate("document.getElementById('testers').open = true")

    def set_name(self, index, value):
        self.open_testers()
        self.page.locator("#names input").nth(index).fill(value)

    def stop_server(self):
        urllib.request.urlopen(urllib.request.Request(
            self.base + "api/shutdown", data=b"{}", method="POST",
            headers={"Content-Type": "application/json"}), timeout=5)
        # Espera a que deje de atender y cierra el socket: así el navegador recibe
        # "conexión rechazada" de forma inmediata, como con un servidor realmente caído.
        self.server.shutdown()
        self.server.server_close()

    # --- pruebas --------------------------------------------------------
    def test_cli_button_switches_with_generation_and_names(self):
        self.load_files()
        self.assertTrue(self.visible("#cli"))
        self.assertEqual(self.page.locator("#downloads button.cli").count(), 0)
        self.generate()
        self.assertFalse(self.visible("#cli"))
        self.assertTrue(self.visible("#downloads button.cli"))
        self.set_name(0, "Otro")
        self.assertFalse(self.visible("#downloads button.cli"))
        self.assertTrue(self.visible("#cli"))
        self.generate()
        expect(self.page.locator("#downloads button.cli")).to_be_visible()
        self.open_testers()
        self.page.fill("#count", "3")
        self.page.dispatch_event("#count", "input")
        self.assertFalse(self.visible("#downloads button.cli"))
        self.assertTrue(self.visible("#cli"))

    def test_all_button_downloads_one_zip_with_four_files(self):
        self.load_files()
        self.generate()
        with self.page.expect_download() as d:
            self.page.click("#downloads button.all")
        self.assertEqual(d.value.suggested_filename, web.BUNDLE_FILENAME)
        with zipfile.ZipFile(d.value.path()) as z:
            self.assertEqual(sorted(z.namelist()), sorted([
                "postman_collection.json", "distribucion_ejecucion_por_tester.zip",
                "comandos_grpcurl_por_tester.zip", "casos_detallados_por_tester.zip",
            ]))

    def test_cli_txt_has_command_and_testers(self):
        self.load_files()
        self.generate()
        with self.page.expect_download() as d:
            self.page.click("#downloads button.cli")
        txt = Path(d.value.path()).read_bytes().decode("utf-8-sig")
        self.assertEqual(d.value.suggested_filename, "instrucciones_cli.txt")
        self.assertIn('python cli_menu/main.py --json "RUTA\\casos.json"', txt)
        self.assertIn("Testers usados: Tester 1, Tester 2", txt)

    def test_names_that_cannot_go_in_cli_block_download(self):
        self.load_files()
        self.set_name(0, "")
        self.page.click("#cli")
        expect(self.page.locator("#msg-text")).to_contain_text("Falta el nombre del tester 1")
        self.set_name(0, "B,c")
        self.page.click("#cli")
        expect(self.page.locator("#msg-text")).to_contain_text("coma, comillas o %")

    def test_server_down_after_generation_rescues_configuration(self):
        self.load_files()
        self.generate()
        self.stop_server()
        with self.page.expect_download() as d:
            self.page.click("#downloads button.cli")
        self.assertEqual(d.value.suggested_filename, "instrucciones_cli.txt")
        expect(self.page.locator("#msg-text")).to_contain_text("servidor no responde")

    def test_server_down_before_generation_shows_modal_without_rescue(self):
        self.load_files()
        self.stop_server()
        # Vaciar y volver a elegir el archivo: así el navegador dispara el evento "change".
        self.page.set_input_files("#json", [])
        self.page.set_input_files("#json", str(JSON_PATH))
        expect(self.page.locator("#modal")).to_be_visible(timeout=15000)
        self.assertNotIn("rescatar", self.page.locator("#modal").inner_text())


if __name__ == "__main__":
    unittest.main()
