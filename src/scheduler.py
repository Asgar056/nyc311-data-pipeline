"""Sadə scheduler (APScheduler): pipeline-ı hər gün SCHEDULE_HOUR:SCHEDULE_MINUTE-da işə salır."""

import logging
import os

from apscheduler.schedulers.blocking import BlockingScheduler

from src.pipeline import run_incremental

log = logging.getLogger("scheduler")


def job() -> None:
    try:
        run_incremental()
    except SystemExit as exc:  # gate fail və s. scheduler-i öldürməsin
        log.error("pipeline run failed (exit %s); see ops.run_history", exc.code)
    except Exception:
        log.exception("pipeline run crashed")


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
    hour = os.getenv("SCHEDULE_HOUR", "3")
    minute = os.getenv("SCHEDULE_MINUTE", "0")
    sched = BlockingScheduler()
    sched.add_job(job, "cron", hour=hour, minute=minute, max_instances=1, coalesce=True)
    log.info("scheduler started: daily at %s:%s", hour, minute)
    sched.start()
