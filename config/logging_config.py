"""Structured logging configuration with secret redaction."""

import logging
from logging.handlers import RotatingFileHandler
from pathlib import Path
import re
import sys

from config.settings import get_settings


class _SafeStreamHandler(logging.StreamHandler):
    """StreamHandler that resolves sys.stderr dynamically and skips closed streams safely."""

    def emit(self, record: logging.LogRecord) -> None:
        stream = sys.stderr
        if stream is None or getattr(stream, "closed", False):
            return
        self.stream = stream
        try:
            super().emit(record)
        except ValueError:
            # Guard against teardown race if pytest closes captured stderr mid-emit
            return

    def flush(self) -> None:
        stream = sys.stderr
        if stream is None or getattr(stream, "closed", False):
            return
        self.stream = stream
        try:
            super().flush()
        except ValueError:
            return


class SecretRedactingFilter(logging.Filter):
    """Mask API keys or Bearer tokens if accidentally present in log messages."""

    _patterns = [
        (re.compile(r"sk-[A-Za-z0-9_\-]{12,}"), "sk-***REDACTED***"),
        (re.compile(r"Bearer\s+[A-Za-z0-9\-._~+/]+=*"), "Bearer ***REDACTED***"),
        (re.compile(r"\b(?:ghp_[A-Za-z0-9]{20,}|github_pat_[A-Za-z0-9_]{20,})\b"), "ghp_***REDACTED***"),
        (re.compile(r"\bAIza[A-Za-z0-9_\-]{20,}\b"), "AIza***REDACTED***"),
        (re.compile(r"(postgres(?:ql)?(?:\+\w+)?://[^:\s]+:)([^@\s]+)(@)"), r"\1***REDACTED***\3"),
    ]

    def filter(self, record: logging.LogRecord) -> bool:
        try:
            rendered = record.getMessage()
        except Exception:
            rendered = str(record.msg)
        redacted = rendered
        for pattern, replacement in self._patterns:
            redacted = pattern.sub(replacement, redacted)
        if redacted != rendered:
            record.msg = redacted
            record.args = ()
        return True


def setup_logging() -> logging.Logger:
    """Configure root logger for console and rotating file output."""
    settings = get_settings()
    log_level = getattr(logging, settings.log_level.upper(), logging.INFO)

    logger = logging.getLogger("careerpilot")
    if logger.handlers:
        return logger

    logger.setLevel(log_level)
    formatter = logging.Formatter(
        "%(asctime)s | %(levelname)-8s | %(name)s | %(message)s",
        datefmt="%Y-%m-%d %H:%M:%S",
    )
    redactor = SecretRedactingFilter()

    console_handler = _SafeStreamHandler()
    console_handler.setLevel(log_level)
    console_handler.setFormatter(formatter)
    console_handler.addFilter(redactor)
    logger.addHandler(console_handler)

    try:
        log_path = Path(settings.log_file)
        log_path.parent.mkdir(parents=True, exist_ok=True)
        file_handler = RotatingFileHandler(
            log_path, maxBytes=2_000_000, backupCount=3, encoding="utf-8"
        )
        file_handler.setLevel(log_level)
        file_handler.setFormatter(formatter)
        file_handler.addFilter(redactor)
        logger.addHandler(file_handler)
    except OSError:
        logger.warning("Could not initialize file logging; using console only.")

    return logger
