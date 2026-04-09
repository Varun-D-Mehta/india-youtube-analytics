"""Tests for logging setup."""
import logging

import pytest
import structlog

from src.logging_config import configure_logging


@pytest.fixture(autouse=True)
def reset_structlog():
    """Reset structlog's global state before and after every test in this
    module to prevent configure_logging's cache_logger_on_first_use from
    leaking across tests."""
    structlog.reset_defaults()
    yield
    structlog.reset_defaults()


def test_configure_logging_sets_level():
    configure_logging("DEBUG")
    # Calling get_logger proves the factory is usable; we don't need the instance.
    structlog.get_logger("test")
    assert logging.getLogger().level == logging.DEBUG


def test_configure_logging_produces_structured_output(capsys):
    configure_logging("INFO")
    logger = structlog.get_logger("test")
    logger.info("hello", key="value")
    captured = capsys.readouterr()
    assert "hello" in captured.out
    assert "value" in captured.out
