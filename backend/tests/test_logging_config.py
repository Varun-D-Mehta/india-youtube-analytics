"""Tests for logging setup."""
import logging

import structlog

from src.logging_config import configure_logging


def test_configure_logging_sets_level():
    configure_logging("DEBUG")
    logger = structlog.get_logger("test")
    assert logging.getLogger().level == logging.DEBUG


def test_configure_logging_produces_structured_output(capsys):
    configure_logging("INFO")
    logger = structlog.get_logger("test")
    logger.info("hello", key="value")
    captured = capsys.readouterr()
    assert "hello" in captured.out
    assert "value" in captured.out
