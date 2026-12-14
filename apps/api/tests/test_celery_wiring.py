"""Smoke tests for Celery app wiring — no broker needed."""
from __future__ import annotations


def test_celery_app_has_two_tasks_registered():
    """Both task names must appear in celery_app.tasks after import."""
    from app.scheduled.celery_app import celery_app

    # Force task registration by importing jobs
    import app.scheduled.jobs  # noqa: F401

    registered = list(celery_app.tasks.keys())
    assert "app.scheduled.jobs.daily_plan_generator" in registered
    assert "app.scheduled.jobs.followup_reminder_dispatcher" in registered


def test_beat_schedule_entries():
    """The reminder dispatcher runs on beat; the daily plan does not
    (taken off the schedule 09.12.2026 — nobody saw it, it only cost LLM calls)."""
    from app.scheduled.celery_app import celery_app

    schedule = celery_app.conf.beat_schedule
    assert schedule["followup-reminder-dispatcher"]["task"] == "app.scheduled.jobs.followup_reminder_dispatcher"
    tasks = {entry["task"] for entry in schedule.values()}
    assert "app.scheduled.jobs.daily_plan_generator" not in tasks
