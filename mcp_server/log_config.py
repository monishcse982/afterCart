import json
import logging
from datetime import UTC, datetime
from logging.config import dictConfig
from typing import Any

from asgi_correlation_id import CorrelationIdFilter

from mcp_server.config import mcp_server_settings


class JsonFormatter(logging.Formatter):
    def format(self, record: logging.LogRecord) -> str:
        log: dict[str, Any] = {
            "timestamp": datetime.fromtimestamp(record.created, UTC).isoformat(),
            "correlation_id": getattr(record, "correlation_id", None),
            "level": record.levelname,
            "logger": record.name,
            "message": record.getMessage(),
        }

        if record.exc_info:
            log["exception"] = self.formatException(record.exc_info)
        fields = getattr(record, "fields", None)

        if isinstance(fields, dict):
            for key, value in fields.items():
                if key not in log and key != "exception":
                    log[key] = value

        return json.dumps(log, default=str, ensure_ascii=False)


class PlainFormatter(logging.Formatter):
    def format(self, record: logging.LogRecord) -> str:
        log_message = super().format(record)
        fields = getattr(record, "fields", None)
        if isinstance(fields, dict):
            for key, value in fields.items():
                if isinstance(key, str) and value is not None:
                    log_message += f" {key}={value}"
        return log_message


def setup_logging() -> None:
    log_level = mcp_server_settings.log_level.upper()
    formatter_name = "json" if mcp_server_settings.log_format == "json" else "plain"

    dictConfig(
        {
            "version": 1,
            "disable_existing_loggers": False,
            "filters": {
                "correlation_id": {
                    "()": CorrelationIdFilter,
                    "uuid_length": 32,
                },
            },
            "formatters": {
                "plain": {
                    "()": PlainFormatter,
                    "fmt": "%(asctime)s [%(levelname)s] [%(correlation_id)s] "
                    "%(name)s: %(message)s",
                    "datefmt": "%Y-%m-%d %H:%M:%S",
                },
                "json": {
                    "()": JsonFormatter,
                },
            },
            "handlers": {
                "console": {
                    "class": "logging.StreamHandler",
                    "formatter": formatter_name,
                    "stream": "ext://sys.stdout",
                    "filters": ["correlation_id"],
                },
            },
            "root": {
                "handlers": ["console"],
                "level": log_level,
            },
            "loggers": {
                "uvicorn": {
                    "handlers": ["console"],
                    "level": log_level,
                    "propagate": False,
                },
                "uvicorn.error": {
                    "handlers": ["console"],
                    "level": log_level,
                    "propagate": False,
                },
                "uvicorn.access": {
                    "handlers": ["console"],
                    "level": log_level,
                    "propagate": False,
                },
            },
        }
    )
