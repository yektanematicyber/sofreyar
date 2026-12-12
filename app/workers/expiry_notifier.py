import argparse
import logging

from apscheduler.schedulers.blocking import BlockingScheduler
from apscheduler.triggers.cron import CronTrigger

from app.database import SessionLocal
from app.services.notification_service import generate_expiry_notifications

logger = logging.getLogger("safreyar.worker.expiry")


def run_once() -> int:
    """Runs one daily expiry notification pass across all users."""
    db = SessionLocal()
    try:
        created = generate_expiry_notifications(db)
        logger.info("Expiry notification job created %d notifications", created)
        return created
    finally:
        db.close()


def main() -> None:
    logging.basicConfig(level=logging.INFO)
    parser = argparse.ArgumentParser(description="Safreyar daily expiry notifier worker")
    parser.add_argument(
        "--schedule",
        action="store_true",
        help="Run continuously on a daily schedule (09:00) instead of a single pass.",
    )
    args = parser.parse_args()

    if not args.schedule:
        run_once()
        return

    scheduler = BlockingScheduler()
    scheduler.add_job(run_once, CronTrigger(hour=9, minute=0))
    logger.info("Starting daily expiry notification scheduler (09:00)")
    scheduler.start()


if __name__ == "__main__":
    main()
