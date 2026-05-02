"""
Unified logging setup for GameAutoTest.

Provides consistent logging across all modules with configurable levels.
"""
from __future__ import annotations

import logging
import sys
from pathlib import Path


def setup_logging(
    level: int = logging.INFO,
    log_file: str | None = None,
    module_levels: dict[str, int] | None = None,
) -> logging.Logger:
    """
    Configure root logger with console and optional file output.

    Args:
        level: Default log level for all modules.
        log_file: Optional path to log file.
        module_levels: Optional per-module level overrides
                       (e.g., {"game_auto_test.input": logging.DEBUG}).

    Returns:
        Root logger instance.
    """
    root = logging.getLogger("game_auto_test")
    root.setLevel(level)

    # Clear existing handlers
    root.handlers.clear()

    # Console handler
    console = logging.StreamHandler(sys.stdout)
    console.setLevel(level)
    console.setFormatter(logging.Formatter(
        "[%(asctime)s] %(levelname)-7s %(name)s: %(message)s",
        datefmt="%H:%M:%S",
    ))
    root.addHandler(console)

    # File handler (optional)
    if log_file:
        log_path = Path(log_file)
        log_path.parent.mkdir(parents=True, exist_ok=True)
        file_handler = logging.FileHandler(log_path, encoding="utf-8")
        file_handler.setLevel(logging.DEBUG)
        file_handler.setFormatter(logging.Formatter(
            "%(asctime)s [%(levelname)-7s] %(name)s:%(lineno)d: %(message)s",
            datefmt="%Y-%m-%d %H:%M:%S",
        ))
        root.addHandler(file_handler)

    # Module-level overrides
    if module_levels:
        for module_name, module_level in module_levels.items():
            logging.getLogger(module_name).setLevel(module_level)

    return root


def get_logger(name: str) -> logging.Logger:
    """Get a logger with the game_auto_test prefix."""
    return logging.getLogger(f"game_auto_test.{name}")
