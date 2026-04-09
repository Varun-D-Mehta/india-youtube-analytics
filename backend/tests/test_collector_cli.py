"""Tests for the collector CLI entry point."""
from datetime import date as date_cls

import pytest

from src.collector import _parse_args


def test_parse_args_defaults():
    args = _parse_args([])
    assert args.tier is None
    assert args.snapshot_date is None


def test_parse_args_tier():
    args = _parse_args(["--tier", "2"])
    assert args.tier == 2


def test_parse_args_snapshot_date():
    args = _parse_args(["--snapshot-date", "2026-04-10"])
    assert args.snapshot_date == date_cls(2026, 4, 10)


def test_parse_args_rejects_invalid_tier():
    with pytest.raises(SystemExit):
        _parse_args(["--tier", "5"])
