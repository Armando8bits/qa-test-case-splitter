import logging
from pathlib import Path

_LOG_FILE = Path(__file__).resolve().parents[2] / "logs" / "app_cli.log"  # raíz del proyecto
_configured = False


def get_logger(name: str) -> logging.Logger:
    global _configured
    if not _configured:
        _LOG_FILE.parent.mkdir(parents=True, exist_ok=True)
        logging.basicConfig(
            level=logging.INFO,
            format="%(asctime)s | %(levelname)-8s | %(name)s | %(message)s",
            handlers=[
                logging.FileHandler(_LOG_FILE, encoding="utf-8"),
                logging.StreamHandler(),
            ],
        )
        _configured = True
    return logging.getLogger(name)
