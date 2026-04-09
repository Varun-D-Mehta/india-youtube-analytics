"""Tests for the daily delta computation."""
from datetime import date

from src.deltas import SnapshotLite, compute_daily_deltas


def test_compute_deltas_happy_path():
    yesterday = [
        SnapshotLite(channel_id="UC1", subscribers=100, total_views=10_000),
        SnapshotLite(channel_id="UC2", subscribers=500, total_views=50_000),
    ]
    today = [
        SnapshotLite(channel_id="UC1", subscribers=110, total_views=10_500),
        SnapshotLite(channel_id="UC2", subscribers=495, total_views=50_300),
    ]

    deltas = compute_daily_deltas(
        yesterday=yesterday, today=today, delta_date=date(2026, 4, 10)
    )

    deltas_by_id = {d.channel_id: d for d in deltas}
    assert deltas_by_id["UC1"].view_delta == 500
    assert deltas_by_id["UC1"].subs_delta == 10
    assert deltas_by_id["UC1"].delta_date == date(2026, 4, 10)
    assert deltas_by_id["UC2"].view_delta == 300
    assert deltas_by_id["UC2"].subs_delta == -5


def test_compute_deltas_skips_channels_missing_from_yesterday():
    yesterday = [SnapshotLite(channel_id="UC1", subscribers=100, total_views=10_000)]
    today = [
        SnapshotLite(channel_id="UC1", subscribers=110, total_views=10_500),
        SnapshotLite(channel_id="UC2", subscribers=50, total_views=5_000),
    ]

    deltas = compute_daily_deltas(
        yesterday=yesterday, today=today, delta_date=date(2026, 4, 10)
    )

    assert len(deltas) == 1
    assert deltas[0].channel_id == "UC1"


def test_compute_deltas_skips_channels_missing_from_today():
    yesterday = [
        SnapshotLite(channel_id="UC1", subscribers=100, total_views=10_000),
        SnapshotLite(channel_id="UC2", subscribers=50, total_views=5_000),
    ]
    today = [SnapshotLite(channel_id="UC1", subscribers=110, total_views=10_500)]

    deltas = compute_daily_deltas(
        yesterday=yesterday, today=today, delta_date=date(2026, 4, 10)
    )

    assert len(deltas) == 1
    assert deltas[0].channel_id == "UC1"


def test_compute_deltas_handles_none_values_as_zero():
    yesterday = [SnapshotLite(channel_id="UC1", subscribers=None, total_views=None)]
    today = [SnapshotLite(channel_id="UC1", subscribers=100, total_views=1000)]

    deltas = compute_daily_deltas(
        yesterday=yesterday, today=today, delta_date=date(2026, 4, 10)
    )

    assert len(deltas) == 1
    assert deltas[0].view_delta == 1000
    assert deltas[0].subs_delta == 100


def test_compute_deltas_returns_empty_list_when_both_empty():
    deltas = compute_daily_deltas(
        yesterday=[], today=[], delta_date=date(2026, 4, 10)
    )
    assert deltas == []
