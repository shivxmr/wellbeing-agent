from __future__ import annotations

import json
import logging
import os
from pathlib import Path
from datetime import datetime, timezone
from typing import Any


class JsonFormatter(logging.Formatter):
    def format(self, record: logging.LogRecord) -> str:
        payload: dict[str, Any] = {
            "ts": datetime.now(timezone.utc).isoformat(),
            "level": record.levelname,
            "logger": record.name,
            "msg": record.getMessage(),
        }

        extra_fields = getattr(record, "fields", None)
        if isinstance(extra_fields, dict):
            payload.update(extra_fields)

        if record.exc_info:
            payload["exc_info"] = self.formatException(record.exc_info)

        return json.dumps(payload, ensure_ascii=False)


def _log_file_path() -> Path:
    configured = os.getenv("LOG_FILE")
    if configured:
        return Path(configured).expanduser()
    return Path("wellbeing-agent.log")


def _reconfigure_logger(name: str, *, level: str) -> None:
    logger = logging.getLogger(name)
    logger.handlers = []
    logger.propagate = True
    logger.setLevel(level)


def configure_logging(level: str) -> None:
    root = logging.getLogger()
    root.setLevel(level.upper())

    log_path = _log_file_path()
    log_path.parent.mkdir(parents=True, exist_ok=True)

    handler = logging.FileHandler(log_path, encoding="utf-8")
    handler.setFormatter(JsonFormatter())

    root.handlers = [handler]

    # Keep terminal output quiet: clear handlers configured by uvicorn and
    # route everything through our file handler.
    _reconfigure_logger("uvicorn", level=level.upper())
    _reconfigure_logger("uvicorn.error", level=level.upper())
    _reconfigure_logger("uvicorn.access", level="WARNING")
    _reconfigure_logger("httpx", level="WARNING")
    _reconfigure_logger("google_genai", level="WARNING")
    _reconfigure_logger("google", level="WARNING")


def log_event(logger: logging.Logger, message: str, **fields: Any) -> None:
    logger.info(message, extra={"fields": fields})
