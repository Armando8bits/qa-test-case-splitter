import logging
import os
import uuid
from pathlib import Path

# Un único archivo para el CLI y el servidor web: logs/ en la raíz del proyecto.
# QA_LOG_FILE permite redirigirlo (las pruebas lo usan para no contaminar el log real).
_DEFAULT_LOG_FILE = Path(__file__).resolve().parents[2] / "logs" / "app_cli.log"
_LOG_FILE = Path(os.environ.get("QA_LOG_FILE") or _DEFAULT_LOG_FILE)
RUN_ID = uuid.uuid4().hex[:8]  # identifica esta ejecución (una corrida del CLI o un servidor web)
_configured = False


class _RunFilter(logging.Filter):
    def filter(self, record: logging.LogRecord) -> bool:
        record.run = RUN_ID
        return True


def get_logger(name: str) -> logging.Logger:
    global _configured
    if not _configured:
        _LOG_FILE.parent.mkdir(parents=True, exist_ok=True)
        fmt = logging.Formatter("%(asctime)s | %(levelname)-8s | run=%(run)s | %(name)s | %(message)s")
        file_handler = logging.FileHandler(_LOG_FILE, encoding="utf-8")
        console = logging.StreamHandler()
        console.setLevel(logging.WARNING)  # en consola solo avisos y errores; el detalle va al archivo
        handlers = [file_handler, console]
        for handler in handlers:
            handler.setFormatter(fmt)
            handler.addFilter(_RunFilter())
        logging.basicConfig(level=logging.INFO, handlers=handlers)
        _configured = True
    return logging.getLogger(name)
