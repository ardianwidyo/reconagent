"""Structured JSON logging to stderr with secret redaction."""

import json
import logging
import re
import sys
from collections.abc import Iterable
from typing import TextIO

REDACTED = "[redacted]"
MIN_SECRET_LENGTH = 4
_PATTERNS = (
    re.compile(r"postgres(?:ql)?://\S+", re.IGNORECASE),
    re.compile(r"""password\s*=\s*('(?:\\.|[^'])*'?|\S+)""", re.IGNORECASE),
    re.compile(r"\S*service-account\S*\.json", re.IGNORECASE),
    re.compile(r"\S*credentials\S*\.json", re.IGNORECASE),
)


def redact(text: str, secrets: Iterable[str]) -> str:
    # Longest first, so a password inside a DSN does not break the DSN replacement.
    for secret in sorted(secrets, key=len, reverse=True):
        if len(secret) >= MIN_SECRET_LENGTH:
            text = text.replace(secret, REDACTED)
    for pattern in _PATTERNS:
        text = pattern.sub(REDACTED, text)
    return text


class _JsonFormatter(logging.Formatter):
    def __init__(self, secrets: tuple[str, ...]) -> None:
        super().__init__()
        self._secrets = secrets

    def format(self, record: logging.LogRecord) -> str:
        # Redact before JSON escaping changes the text.
        payload = {
            "level": record.levelname,
            "message": redact(record.getMessage(), self._secrets),
        }
        if record.exc_info:
            payload["exception"] = redact(self.formatException(record.exc_info), self._secrets)
        return json.dumps(payload)


def configure_logging(
    secrets: tuple[str, ...] = (), stream: TextIO | None = None, level: int = logging.INFO
) -> logging.Logger:
    handler = logging.StreamHandler(stream or sys.stderr)
    handler.setFormatter(_JsonFormatter(secrets))
    logger = logging.getLogger("reconagent")
    logger.handlers = [handler]
    logger.setLevel(level)
    logger.propagate = False
    return logger
