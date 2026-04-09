"""Tests for the Plan 4 CLI arg parsers."""
from datetime import date as date_cls

import pytest

from src.discovery import _parse_args as discovery_parse
from src.gtrends import _parse_args as gtrends_parse
from src.trending import _parse_args as trending_parse
from src.videos import _parse_args as videos_parse


def test_trending_parse_defaults():
    args = trending_parse([])
    assert args.snapshot_date is None


def test_trending_parse_snapshot_date():
    args = trending_parse(["--snapshot-date", "2026-04-10"])
    assert args.snapshot_date == date_cls(2026, 4, 10)


def test_gtrends_parse_defaults():
    args = gtrends_parse([])
    assert args.keywords == []


def test_gtrends_parse_keywords():
    args = gtrends_parse(["--keyword", "T-Series", "--keyword", "Zee"])
    assert args.keywords == ["T-Series", "Zee"]


def test_discovery_parse_import_mode():
    args = discovery_parse(["import"])
    assert args.command == "import"


def test_discovery_parse_enrich_mode():
    args = discovery_parse(["enrich", "--limit", "100"])
    assert args.command == "enrich"
    assert args.limit == 100


def test_discovery_parse_rejects_bad_command():
    with pytest.raises(SystemExit):
        discovery_parse(["invalidmode"])


def test_videos_parse_defaults():
    args = videos_parse([])
    assert args.tier == 1
    assert args.limit is None


def test_videos_parse_tier_limit():
    args = videos_parse(["--tier", "2", "--limit", "5"])
    assert args.tier == 2
    assert args.limit == 5
