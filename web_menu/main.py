"""Generador de Artefactos QA - versión web local (sin dependencias).

Levanta un servidor HTTP mínimo (solo librería estándar) en 127.0.0.1, abre el
navegador por defecto y se cierra con Ctrl+C o con el botón "Cerrar" de la página.
No guarda estado: cada petición lleva todo lo necesario.

Uso:  python main.py [--port 47831] [--no-browser]
"""
from __future__ import annotations

import argparse
import base64
import io
import json
import sys
import tempfile
import threading
import uuid
import webbrowser
import zipfile
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import urlparse

BASE_DIR = Path(__file__).resolve().parent
STATIC_DIR = BASE_DIR / "static"

# Reutiliza la lógica del CLI sin duplicarla.
sys.path.insert(0, str(BASE_DIR.parent / "cli_menu"))
from qa_cli import ArtifactManager, JsonParser, QaArtifactError, TesterAssigner, resolve_names  # noqa: E402
from qa_cli.logger_config import get_logger  # noqa: E402

logger = get_logger("web")  # mismo archivo de log que el CLI (logs/ de la raíz)

BUNDLE_FILENAME = "artefactos_qa.zip"
DEFAULT_PORT = 47831  # poco común, para no chocar con otros proyectos
PORT_TRIES = 20
MAX_BODY = 50 * 1024 * 1024
CONTENT_TYPES = {
    ".html": "text/html; charset=utf-8",
    ".css": "text/css; charset=utf-8",
    ".js": "application/javascript; charset=utf-8",
}


def _summary(parsed) -> dict:
    m = parsed.metadata
    return {
        "sp_objetivo": m.sp_objetivo,
        "base_datos": m.base_datos,
        "endpoint": m.endpoint,
        "grpc_host": m.grpc_host,
        "base_url": m.base_url,
        "grpc_service_method": m.grpc_service_method,
        "proto_filename": m.proto_filename,
        "microservicio": m.microservicio,
        "fecha_generacion": m.fecha_generacion,
        "total_casos": len(parsed.test_cases),
        "total_grupos": m.total_grupos,
    }


def _parse(payload: dict):
    json_text = payload.get("json_text")
    proto_name = payload.get("proto_name")
    if not isinstance(json_text, str) or not isinstance(proto_name, str) or not proto_name:
        raise QaArtifactError("Faltan el contenido del JSON o el nombre del .proto.")
    return JsonParser().parse(json_text, proto_name)


def api_parse(payload: dict) -> dict:
    return _summary(_parse(payload))


def _check(payload: dict):
    """Las validaciones de generación, sin escribir nada: las comparten generar y validar."""
    parsed = _parse(payload)
    testers = payload.get("testers", [])
    if not isinstance(testers, list):
        raise QaArtifactError("La lista de testers no es válida.")
    # Los nombres repetidos no bloquean: se numeran ("Ana 1", "Ana 2") y se devuelve un aviso.
    resolved = resolve_names([str(n) for n in testers])
    assignments = TesterAssigner().assign(parsed.test_cases, resolved.names)
    logger.info("Testers web (%d): %s; casos: %d", len(resolved.names), ", ".join(resolved.names), len(parsed.test_cases))
    for warning in resolved.warnings:
        logger.warning("Testers web: %s", warning)
    return parsed, resolved, assignments


def api_validate(payload: dict) -> dict:
    _, resolved, _ = _check(payload)
    return {"warnings": resolved.warnings}


def api_generate(payload: dict) -> dict:
    parsed, resolved, assignments = _check(payload)
    with tempfile.TemporaryDirectory() as tmp:  # ArtifactManager escribe a disco; se descarta
        artifacts = ArtifactManager(output_dir=Path(tmp)).generate(parsed, assignments)

    files = [
        (ArtifactManager.POSTMAN_FILENAME, "application/json", artifacts.postman_collection),
        (ArtifactManager.TXT_ZIP_FILENAME, "application/zip", artifacts.txt_distribution),
        (ArtifactManager.GRPCURL_ZIP_FILENAME, "application/zip", artifacts.grpcurl_commands),
        (ArtifactManager.DETAILED_TXT_ZIP_FILENAME, "application/zip", artifacts.detailed_txt_cases),
    ]
    # Un único .zip con los cuatro archivos (para descargar todo de una vez).
    bundle = io.BytesIO()
    with zipfile.ZipFile(bundle, "w", zipfile.ZIP_DEFLATED) as z:
        for n, _, data in files:
            z.writestr(n, data)
    return {
        "warnings": resolved.warnings,
        "bundle": {"name": BUNDLE_FILENAME, "mime": "application/zip", "data": base64.b64encode(bundle.getvalue()).decode("ascii")},
        "assignments": [
            {
                "tester": a.tester_name,
                "casos": len(a.test_cases),
                "primero": a.test_cases[0].id if a.test_cases else "-",
                "ultimo": a.test_cases[-1].id if a.test_cases else "-",
            }
            for a in assignments
        ],
        "files": [
            {"name": n, "mime": mime, "data": base64.b64encode(data).decode("ascii")}
            for n, mime, data in files
        ],
    }


class Handler(BaseHTTPRequestHandler):
    server_version = "QAWeb"

    def log_message(self, format: str, *args) -> None:  # noqa: A002 - silencia el log por petición
        pass

    # --- utilidades -------------------------------------------------------
    def _send(self, status: int, body: bytes, ctype: str) -> None:
        self.send_response(status)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(body)

    def _json(self, status: int, data: dict) -> None:
        self._send(status, json.dumps(data, ensure_ascii=False).encode("utf-8"), "application/json")

    def _trusted(self) -> bool:
        """Evita que otras páginas abiertas en el navegador usen la API (CSRF / DNS rebinding)."""
        host = (self.headers.get("Host") or "").rsplit(":", 1)[0]
        if host not in ("127.0.0.1", "localhost"):
            return False
        origin = self.headers.get("Origin")
        return origin is None or urlparse(origin).hostname in ("127.0.0.1", "localhost")

    # --- rutas ------------------------------------------------------------
    def do_GET(self) -> None:
        if not self._trusted():
            return self._json(403, {"error": "Acceso no permitido."})
        path = urlparse(self.path).path
        name = "index.html" if path == "/" else path.lstrip("/")
        target = (STATIC_DIR / name).resolve()
        if STATIC_DIR not in target.parents or not target.is_file():
            return self._json(404, {"error": "No encontrado."})
        ctype = CONTENT_TYPES.get(target.suffix, "application/octet-stream")
        self._send(200, target.read_bytes(), ctype)

    def do_POST(self) -> None:
        if not self._trusted():
            return self._json(403, {"error": "Acceso no permitido."})
        path = urlparse(self.path).path
        if path == "/api/shutdown":
            logger.info("Servidor apagado desde la página")
            self._json(200, {"ok": True})
            threading.Thread(target=self.server.shutdown, daemon=True).start()
            return
        handlers = {"/api/parse": api_parse, "/api/validate": api_validate, "/api/generate": api_generate}
        handler = handlers.get(path)
        if handler is None:
            return self._json(404, {"error": "No encontrado."})

        req = uuid.uuid4().hex[:6]  # identifica esta petición en el log
        length = int(self.headers.get("Content-Length") or 0)
        if length <= 0 or length > MAX_BODY:
            logger.warning("[%s] %s rechazado: cuerpo vacío o demasiado grande (%d bytes)", req, path, length)
            return self._json(400, {"error": "Cuerpo de la petición vacío o demasiado grande."})
        try:
            payload = json.loads(self.rfile.read(length).decode("utf-8"))
            if not isinstance(payload, dict):
                raise ValueError
        except (ValueError, UnicodeDecodeError):
            logger.warning("[%s] %s rechazado: petición no es un objeto JSON", req, path)
            return self._json(400, {"error": "Petición inválida."})

        logger.info("[%s] %s recibido", req, path)
        try:
            result = handler(payload)
            logger.info("[%s] %s correcto", req, path)
            self._json(200, result)
        except QaArtifactError as exc:
            logger.warning("[%s] %s rechazado por validacion: %s", req, path, exc)
            self._json(422, {"error": str(exc)})
        except Exception as exc:  # noqa: BLE001 - barrera final; el cliente recibe el detalle
            logger.exception("[%s] %s fallo inesperado", req, path)
            self._json(500, {"error": f"Error inesperado: {exc}"})


class _Server(ThreadingHTTPServer):
    # En Windows SO_REUSEADDR permite que dos procesos compartan el mismo puerto sin error;
    # sin esto, un puerto ya ocupado por otro proyecto no se detectaría.
    allow_reuse_address = False


def _bind(start_port: int) -> ThreadingHTTPServer:
    for port in range(start_port, start_port + PORT_TRIES):
        try:
            return _Server(("127.0.0.1", port), Handler)
        except OSError:
            continue
    raise SystemExit(f"No hay puertos libres entre {start_port} y {start_port + PORT_TRIES - 1}.")


def main() -> None:
    parser = argparse.ArgumentParser(description="Generador de Artefactos QA - web local")
    parser.add_argument("--port", type=int, default=DEFAULT_PORT, help=f"Puerto inicial (def. {DEFAULT_PORT})")
    parser.add_argument("--no-browser", action="store_true", help="No abrir el navegador")
    args = parser.parse_args()

    server = _bind(args.port)
    url = f"http://127.0.0.1:{server.server_address[1]}/"
    logger.info("Servidor web iniciado en %s", url)
    print(f"Generador de Artefactos QA en {url}\nCtrl+C o el botón 'Cerrar' para terminar.")
    if not args.no_browser:
        threading.Timer(0.4, webbrowser.open, args=(url,)).start()
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        server.server_close()
        logger.info("Servidor web detenido")


if __name__ == "__main__":
    main()
