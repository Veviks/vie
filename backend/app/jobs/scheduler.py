"""APScheduler inside the FastAPI process. Railway keeps the backend always on."""

import logging

from apscheduler.schedulers.background import BackgroundScheduler

from app.db import SessionLocal
from app.services import (
    ahead,
    day_recap,
    demo,
    food,
    mail,
    money_week,
    month_review,
    pauses,
    pillars,
    problems,
    reminders,
    tasks,
    workouts,
)

logger = logging.getLogger(__name__)


def run_reminders() -> None:
    try:
        with SessionLocal() as db:
            reminders.send_due(db)
    except Exception:
        logger.exception("Reminder job failed")
    try:
        with SessionLocal() as db:
            tasks.send_due(db)
    except Exception:
        logger.exception("Task reminder job failed")
    try:
        with SessionLocal() as db:
            pauses.send_due(db)
    except Exception:
        logger.exception("Sit on it job failed")
    try:
        with SessionLocal() as db:
            problems.send_due(db)
    except Exception:
        logger.exception("Problem alerts job failed")


def run_ahead_of_pace() -> None:
    try:
        with SessionLocal() as db:
            ahead.run(db)
    except Exception:
        logger.exception("Ahead-of-pace job failed")


def run_morning_pillars() -> None:
    try:
        with SessionLocal() as db:
            pillars.run_morning(db)
    except Exception:
        logger.exception("Morning pillars job failed")


def run_food() -> None:
    try:
        with SessionLocal() as db:
            food.run(db)
    except Exception:
        logger.exception("Food job failed")


def run_before_workouts() -> None:
    try:
        with SessionLocal() as db:
            workouts.run(db)
    except Exception:
        logger.exception("Before-workout job failed")


def run_month_review() -> None:
    try:
        with SessionLocal() as db:
            month_review.run(db)
    except Exception:
        logger.exception("Month review job failed")


def run_money_week() -> None:
    try:
        with SessionLocal() as db:
            money_week.run(db)
    except Exception:
        logger.exception("Weekly money insight job failed")


def run_day_recap() -> None:
    try:
        with SessionLocal() as db:
            day_recap.run(db)
    except Exception:
        logger.exception("Evening summary job failed")


def run_mail() -> None:
    try:
        with SessionLocal() as db:
            mail.run(db)
    except Exception:
        logger.exception("Mail summary job failed")


def run_demo_cleanup() -> None:
    try:
        with SessionLocal() as db:
            demo.clean_up(db)
    except Exception:
        logger.exception("Demo cleanup failed")


def start() -> BackgroundScheduler:
    scheduler = BackgroundScheduler(timezone="UTC")
    # Every minute, a few seconds in. Duplicates are impossible: each reminder has a dedupe key.
    scheduler.add_job(
        run_reminders, "cron", minute="*", second=5, id="reminders", max_instances=1, coalesce=True
    )
    # Hourly; each user is checked during their local 8 PM hour.
    scheduler.add_job(
        run_ahead_of_pace, "cron", minute=2, id="ahead_of_pace", max_instances=1, coalesce=True
    )
    # Hourly; each user's pillars are made during their local 6 AM hour, before reminders.
    scheduler.add_job(
        run_morning_pillars, "cron", minute=1, id="morning_pillars", max_instances=1, coalesce=True
    )
    # Every 5 minutes: reminders about 30 minutes before a calendar workout.
    scheduler.add_job(
        run_before_workouts,
        "cron",
        minute="*/5",
        second=20,
        id="before_workouts",
        max_instances=1,
        coalesce=True,
    )
    scheduler.add_job(
        run_food, "cron", minute="*/15", second=40, id="food", max_instances=1, coalesce=True
    )
    # Hourly; last month's review goes out on one of a new month's first days.
    scheduler.add_job(
        run_month_review, "cron", minute=4, id="month_review", max_instances=1, coalesce=True
    )
    # Hourly; last week's money insight goes out on Sunday at 8 AM local time.
    scheduler.add_job(
        run_money_week, "cron", minute=0, second=30, id="money_week", max_instances=1, coalesce=True
    )
    # Every 5 minutes: how the day went, about an hour before each user's bedtime.
    scheduler.add_job(
        run_day_recap,
        "cron",
        minute="*/5",
        second=35,
        id="day_recap",
        max_instances=1,
        coalesce=True,
    )
    # Hourly; the Gmail summary goes out during each user's local 8 AM hour.
    scheduler.add_job(run_mail, "cron", minute=6, id="mail", max_instances=1, coalesce=True)
    scheduler.add_job(
        run_demo_cleanup,
        "cron",
        minute="*/10",
        second=50,
        id="demo",
        max_instances=1,
        coalesce=True,
    )
    scheduler.start()
    logger.info("Scheduler started")
    return scheduler
