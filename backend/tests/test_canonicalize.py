"""Tests for the canonical_key normalization function."""
from src.canonicalize import canonical_key


def test_canonical_key_lowercases():
    assert canonical_key("T-Series") == "tseries"
    assert canonical_key("NETFLIX INDIA") == "netflixindia"


def test_canonical_key_strips_punctuation():
    assert canonical_key("T-Series") == "tseries"
    assert canonical_key("T Series!") == "tseries"
    assert canonical_key("T&Series") == "tseries"
    assert canonical_key("T.Series") == "tseries"


def test_canonical_key_collapses_whitespace():
    assert canonical_key("T Series") == "tseries"
    assert canonical_key("T  Series") == "tseries"
    assert canonical_key("T\tSeries") == "tseries"
    assert canonical_key("T\nSeries") == "tseries"


def test_canonical_key_strips_leading_trailing():
    assert canonical_key("  T-Series  ") == "tseries"


def test_canonical_key_handles_unicode():
    assert canonical_key("टी-सीरीज़") == "टीसीरीज़"


def test_canonical_key_empty_and_whitespace_only():
    assert canonical_key("") == ""
    assert canonical_key("   ") == ""
    assert canonical_key("!!!") == ""


def test_canonical_key_numeric():
    assert canonical_key("Channel 4") == "channel4"
    assert canonical_key("News 18") == "news18"
