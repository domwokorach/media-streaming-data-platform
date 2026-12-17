"""Structured JSON logging with an in-memory ring buffer for admin inspection."""
import json
import logging
import re
from collections import deque

RING: deque = deque(maxlen=500)
_SECRET = re.compile(r"(?i)(key|token|secret|authorization|password)=[^\s&]+")


class JsonFormatter(logging.Formatter):
    def format(self, record: logging.LogRecord) -> str:
        entry = {"ts": self.formatTime(record, "%Y-%m-%dT%H:%M:%S%z"), "level": record.levelname,
                 "logger": record.name, "msg": _SECRET.sub(r"\1=[redacted]", record.getMessage())}
        entry.update(getattr(record, "ctx", {}))
        if record.exc_info:
            entry["exc"] = record.exc_info[0].__name__ if record.exc_info[0] else None
        return json.dumps(entry, default=str)


class _Ring(logging.Handler):
    def emit(self, record: logging.LogRecord) -> None:
        RING.append(json.loads(JsonFormatter().format(record)))


def configure(level: str = "INFO") -> None:
    root = logging.getLogger("tv")
    if getattr(root, "_configured", False):
        return
    handler = logging.StreamHandler()
    handler.setFormatter(JsonFormatter())
    root.addHandler(handler)
    root.addHandler(_Ring())
    root.setLevel(level)
    root.propagate = False
    root._configured = True  # type: ignore[attr-defined]


def log(logger: logging.Logger, level: int, msg: str, **ctx) -> None:
    logger.log(level, msg, extra={"ctx": ctx})
