"""Tests for APScheduler wiring."""
from src.scheduler import JOB_IDS, build_scheduler


def test_build_scheduler_creates_all_expected_jobs():
    sched = build_scheduler()
    job_ids = {job.id for job in sched.get_jobs()}
    assert job_ids == JOB_IDS
    assert not sched.running
    # Scheduler is returned stopped; shutdown is a no-op guard for safety
    if sched.running:
        sched.shutdown(wait=False)


def test_job_ids_is_stable():
    assert "tier1_daily" in JOB_IDS
    assert "trending_daily" in JOB_IDS
    assert "partitions_monthly" in JOB_IDS
    assert "raw_cleanup_monthly" in JOB_IDS
    assert "videos_tier1_daily" in JOB_IDS
