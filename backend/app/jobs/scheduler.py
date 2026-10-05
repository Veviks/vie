"""APScheduler inside the FastAPI process. Railway keeps the backend always on."""

import logging

from apscheduler.schedulers.background import BackgroundScheduler

from app.db import SessionLocal
from app.services import reminders

logger = logging.getLogger(__name__)


def run_reminders() -> None:
    try:
        with SessionLocal() as db:
            reminders.send_due(db)
    except Exception:
        logger.exception("Reminder job failed")


def start() -> BackgroundScheduler:
    scheduler = BackgroundScheduler(timezone="UTC")
    # Every minute, a few seconds in. Duplicates are impossible: each reminder has a dedupe key.
    scheduler.add_job(
        run_reminders, "cron", minute="*", second=5, id="reminders", max_instances=1, coalesce=True
    )
    scheduler.start()
    logger.info("Scheduler started")
    return scheduler
