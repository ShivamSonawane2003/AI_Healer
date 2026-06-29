"""
Structured logging setup using structlog.

Logger routing (all propagate to root → api.log):

  Prefix                      → File
  ─────────────────────────────────────────────
  root                        → api.log + error.log + console
  ai_healer.worker.*          → worker.log
  src.workers.*               → worker.log
  ai_healer.worker.analysis   → worker.log
  src.services.*              → worker.log
  ai_healer.healing.*         → healing.log
  src.core.healing.*          → healing.log
  src.core.selectors.*        → healing.log
  src.core.patching.*         → healing.log
  ai_healer.ml.*              → ml.log
  src.ml.*                    → ml.log
  src.core.chunking.*         → ml.log (chunking counts as ML pipeline)
  src.core.processing.*       → ml.log
  src.llm.*                   → ml.log
  src.agents.*                → agents.log (3-agent pipeline)
"""

from __future__ import annotations

import logging
import sys
from logging.handlers import RotatingFileHandler
from pathlib import Path

import structlog


def setup_logging(debug: bool = False, log_dir: str = "./logs") -> None:
    """Configure structured logging for the application."""
    log_path = Path(log_dir)
    log_path.mkdir(parents=True, exist_ok=True)

    log_level = logging.DEBUG if debug else logging.INFO
    _MB = 50 * 1024 * 1024  # 50 MB per file

    # ── Formatters ─────────────────────────────────────────────────────────
    plain_fmt = logging.Formatter(
        fmt="%(asctime)s [%(levelname)-8s] %(name)s: %(message)s",
        datefmt="%Y-%m-%dT%H:%M:%S",
    )

    def _make_file_handler(path: Path, level: int) -> RotatingFileHandler:
        h = RotatingFileHandler(
            str(path), maxBytes=_MB, backupCount=5, encoding="utf-8"
        )
        h.setLevel(level)
        h.setFormatter(plain_fmt)
        return h

    # ── Root logger → api.log + error.log + console ───────────────────────
    root = logging.getLogger()
    root.setLevel(log_level)
    root.handlers.clear()

    # UTF-8 safe console handler without wrapping/closing stdout.
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    console_handler = logging.StreamHandler(sys.stdout)
    console_handler.setLevel(log_level)
    console_handler.setFormatter(plain_fmt)

    root.addHandler(console_handler)
    root.addHandler(_make_file_handler(log_path / "api.log",   logging.INFO))
    root.addHandler(_make_file_handler(log_path / "error.log", logging.ERROR))


    # ── Category routing ────────────────────────────────────────────────────
    #  Each entry: (list_of_logger_prefixes, log_file, min_level)
    categories = [
        (
            ["ai_healer.worker", "src.workers", "src.services"],
            log_path / "worker.log",
            logging.DEBUG,
        ),
        (
            [
                "ai_healer.healing",
                "src.core.healing",
                "src.core.selectors",
                "src.core.patching",
                "src.core.ingestion",
                "src.core.validation",
            ],
            log_path / "healing.log",
            logging.DEBUG,
        ),
        (
            [
                "ai_healer.ml",
                "src.ml",
                "src.llm",
                "src.core.chunking",
                "src.core.processing",
                "src.rag",
            ],
            log_path / "ml.log",
            logging.INFO,
        ),
        (
            ["src.agents"],
            log_path / "agents.log",
            logging.DEBUG,
        ),
    ]

    for prefixes, file_path, level in categories:
        handler = _make_file_handler(file_path, level)
        for prefix in prefixes:
            cat_logger = logging.getLogger(prefix)
            cat_logger.setLevel(level)
            if handler not in cat_logger.handlers:
                cat_logger.addHandler(handler)
            cat_logger.propagate = True   # still flows up to root → api.log

    # ── structlog configuration ────────────────────────────────────────────
    shared_processors: list[structlog.types.Processor] = [
        structlog.contextvars.merge_contextvars,
        structlog.processors.add_log_level,
        structlog.processors.TimeStamper(fmt="iso"),
        structlog.processors.StackInfoRenderer(),
        structlog.processors.format_exc_info,
        structlog.processors.UnicodeDecoder(),
    ]

    structlog.configure(
        processors=[
            *shared_processors,
            structlog.stdlib.ProcessorFormatter.wrap_for_formatter,
        ],
        wrapper_class=structlog.make_filtering_bound_logger(log_level),
        context_class=dict,
        logger_factory=structlog.stdlib.LoggerFactory(),
        cache_logger_on_first_use=True,
    )

    # JSON formatter for all file handlers; console stays plain
    json_formatter = structlog.stdlib.ProcessorFormatter(
        processor=structlog.processors.JSONRenderer(),
        foreign_pre_chain=shared_processors,
    )
    for h in root.handlers:
        if isinstance(h, RotatingFileHandler):
            h.setFormatter(json_formatter)

    # ── Silence noisy third-party loggers ─────────────────────────────────
    for noisy in (
        "urllib3", "httpx", "httpcore", "asyncio",
        "playwright", "chromadb", "sentence_transformers",
        "asyncpg",
        # HuggingFace download infrastructure — extremely chatty at DEBUG
        "filelock", "huggingface_hub", "huggingface_hub.utils",
        "huggingface_hub.file_download", "fsspec", "tqdm",
        "transformers", "torch",
        # SQLAlchemy — suppress DDL/query chatter in non-debug mode
        "sqlalchemy", "sqlalchemy.engine", "sqlalchemy.pool",
        "sqlalchemy.dialects", "sqlalchemy.orm",
    ):
        logging.getLogger(noisy).setLevel(logging.WARNING)


def get_logger(name: str | None = None) -> structlog.stdlib.BoundLogger:
    """Get a structured logger instance."""
    return structlog.get_logger(name)
