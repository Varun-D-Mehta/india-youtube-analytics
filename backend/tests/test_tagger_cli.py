"""Tests for the tagger CLI argument parser."""
import pytest

from src.tagger import _parse_args


def test_parse_args_defaults():
    args = _parse_args([])
    assert args.tier is None
    assert args.limit is None
    assert args.channel_id is None


def test_parse_args_tier():
    args = _parse_args(["--tier", "1"])
    assert args.tier == 1


def test_parse_args_limit():
    args = _parse_args(["--limit", "50"])
    assert args.limit == 50


def test_parse_args_channel_id():
    args = _parse_args(["--channel-id", "UCabc"])
    assert args.channel_id == "UCabc"


def test_parse_args_rejects_invalid_tier():
    with pytest.raises(SystemExit):
        _parse_args(["--tier", "9"])
