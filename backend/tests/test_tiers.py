"""Tests for tier assignment logic."""
from src.tiers import TIER_1_SUBS_THRESHOLD, TIER_2_SUBS_THRESHOLD, assign_tier


def test_assign_tier_thresholds():
    # Tier 1: >= 10M subs
    assert assign_tier(10_000_000) == 1
    assert assign_tier(285_000_000) == 1

    # Tier 2: >= 1M and < 10M
    assert assign_tier(9_999_999) == 2
    assert assign_tier(1_000_000) == 2
    assert assign_tier(1_500_000) == 2

    # Tier 3: < 1M
    assert assign_tier(999_999) == 3
    assert assign_tier(0) == 3
    assert assign_tier(100) == 3


def test_assign_tier_handles_none_as_tier_3():
    assert assign_tier(None) == 3


def test_threshold_constants_are_exported():
    assert TIER_1_SUBS_THRESHOLD == 10_000_000
    assert TIER_2_SUBS_THRESHOLD == 1_000_000
