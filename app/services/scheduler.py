from datetime import date
from uuid import UUID

from apscheduler.schedulers.asyncio import AsyncIOScheduler
from apscheduler.triggers.interval import IntervalTrigger

from app.helper.handler import process_and_send_report
from app.core.logger import logger

scheduler = AsyncIOScheduler()

async def send_test_report():
    try:
        logger.info("Starting scheduled report")

        await process_and_send_report(
            plant_id=UUID("019e547d-b0ee-74c8-90d3-307f3931ad55"),
            to_number="whatsapp:+918238253101",
            report_date=date.today(),
        )
        logger.info("Scheduled report sent")

    except Exception:
        logger.exception("Scheduled report failed")

def start_scheduler():
    print("start scheuler")
    scheduler.add_job(
        send_test_report,
        IntervalTrigger(seconds=30),  #test every 2 mins
        id="plant_report_test",
        replace_existing=True,
    )
    scheduler.start()
    logger.info("Scheduler started")