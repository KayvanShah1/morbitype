"""Explicit console and optional rotating-file logging."""

import logging
from logging.handlers import RotatingFileHandler

from rich.console import Console
from rich.logging import RichHandler

from morbitype.settings import CommonSettings, get_settings

_BUILTIN_KEYS = set(logging.makeLogRecord({}).__dict__) | {"message", "asctime"}
_TIMING_KEYS = ("started_at_utc", "ended_at_utc", "duration_ms", "duration_human")


class ContextAwareFormatter(logging.Formatter):
    """Append operation metadata followed by timing metadata."""

    def format(self, record: logging.LogRecord) -> str:
        base = super().format(record)
        keys = set(record.__dict__) - _BUILTIN_KEYS
        operation = " ".join(f"{key}={record.__dict__[key]}" for key in sorted(keys - set(_TIMING_KEYS)))
        timing = " ".join(f"{key}={record.__dict__[key]}" for key in _TIMING_KEYS if key in keys)
        return " | ".join(part for part in (base, operation, timing) if part)


def get_logger(name: str, settings: CommonSettings | None = None) -> logging.Logger:
    """Configure a named logger on first use. Never log secrets or raw clinical notes."""
    logger = logging.getLogger(name)
    if logger.handlers:
        return logger

    config = settings or get_settings()
    options = config.logging
    level = getattr(logging, options.level.upper(), logging.INFO)
    logger.setLevel(level)
    logger.propagate = False

    if options.console_enabled:
        handler = RichHandler(console=Console(stderr=True), rich_tracebacks=True)
        handler.setFormatter(ContextAwareFormatter("%(name)s - %(message)s"))
        logger.addHandler(handler)

    if options.file_enabled:
        path = config.log_dir / options.file_name
        path.parent.mkdir(parents=True, exist_ok=True)
        file_handler = RotatingFileHandler(
            path, maxBytes=options.max_bytes, backupCount=options.backup_count, delay=True, encoding="utf-8"
        )
        file_handler.setFormatter(ContextAwareFormatter("%(asctime)s - %(name)s - %(levelname)s - %(message)s"))
        logger.addHandler(file_handler)

    if not logger.handlers:
        logger.addHandler(logging.NullHandler())

    return logger
