"""Structured logging configuration for the backend."""

import logging
import sys


def configure_logging(debug: bool = False) -> None:
    """Configure consistent console logging with level based on debug mode."""
    level = logging.DEBUG if debug else logging.INFO
    logging.basicConfig(
        level=level,
        format="%(asctime)s | %(levelname)s | %(name)s | %(message)s",
        handlers=[logging.StreamHandler(sys.stdout)],
        force=True,
    )

