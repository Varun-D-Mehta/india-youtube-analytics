"""Tests for the API key pool."""
import pytest

from src.api_keys import ApiKeyPool, ApiKeyRecord


def test_pool_from_env_reads_all_matching_keys(monkeypatch):
    monkeypatch.setenv("YT_API_KEY_PRIMARY", "key_primary_value")
    monkeypatch.setenv("YT_API_KEY_FALLBACK_1", "key_fallback_1_value")
    monkeypatch.setenv("YT_API_KEY_FALLBACK_2", "key_fallback_2_value")
    monkeypatch.setenv("UNRELATED_ENV", "ignored")

    pool = ApiKeyPool.from_env()

    names = {rec.name for rec in pool.records}
    assert names == {"primary", "fallback_1", "fallback_2"}
    values = {rec.key for rec in pool.records}
    assert values == {
        "key_primary_value",
        "key_fallback_1_value",
        "key_fallback_2_value",
    }


def test_pool_from_env_skips_empty_keys(monkeypatch):
    monkeypatch.setenv("YT_API_KEY_PRIMARY", "real_key")
    monkeypatch.setenv("YT_API_KEY_FALLBACK_1", "")
    monkeypatch.delenv("YT_API_KEY_FALLBACK_2", raising=False)

    pool = ApiKeyPool.from_env()

    assert len(pool.records) == 1
    assert pool.records[0].name == "primary"


def test_pool_from_env_raises_when_no_keys(monkeypatch):
    for var in ["YT_API_KEY_PRIMARY", "YT_API_KEY_FALLBACK_1", "YT_API_KEY_FALLBACK_2"]:
        monkeypatch.delenv(var, raising=False)

    with pytest.raises(RuntimeError, match="No YT_API_KEY_"):
        ApiKeyPool.from_env()
