from __future__ import annotations

import logging
from zoneinfo import ZoneInfo

from apscheduler.schedulers.background import BackgroundScheduler
from apscheduler.triggers.cron import CronTrigger

from app.apattern import notify, pipeline, service
from app.apattern.config import cfg

log = logging.getLogger("apattern")


def _hour_minute(spec: str) -> tuple[int, int]:
    clock = spec.strip().split()[-1]
    hour, minute = clock.split(":")
    return int(hour), int(minute)


def start() -> BackgroundScheduler:
    schedule = cfg().get("schedule") or {}
    zone = ZoneInfo(str(schedule.get("timezone") or "Asia/Shanghai"))
    nightly = _hour_minute(str(schedule.get("nightly") or "00:10"))
    evening = _hour_minute(str(schedule.get("evening") or "18:10"))
    weekly = str(schedule.get("weekly_sync") or "sat 08:10")
    week_day = weekly.split()[0] if " " in weekly.strip() else "sat"
    week_clock = _hour_minute(weekly)

    scheduler = BackgroundScheduler(timezone=zone)
    job_args = {"misfire_grace_time": 6 * 3600, "coalesce": True, "max_instances": 1}
    def _nightly() -> None:
        # 先更新行情，再扫描发信。汇总邮件不受 23:00–07:30 免打扰限制。
        try:
            service.guarded("nightly", lambda: service.run_cycle(False))
        except Exception:
            log.exception("夜间更新失败")
        try:
            service.publish_daily_report()
        except Exception:
            log.exception("每日报告失败")

    scheduler.add_job(
        _nightly,
        CronTrigger(hour=nightly[0], minute=nightly[1], timezone=zone),
        id="apattern-nightly",
        replace_existing=True,
        **job_args,
    )
    scheduler.add_job(
        lambda: service.guarded("evening", lambda: service.run_cycle(False)),
        CronTrigger(hour=evening[0], minute=evening[1], timezone=zone),
        id="apattern-evening",
        replace_existing=True,
        **job_args,
    )
    scheduler.add_job(
        lambda: service.guarded("universe", pipeline.sync_universe),
        CronTrigger(day_of_week=week_day, hour=week_clock[0], minute=week_clock[1], timezone=zone),
        id="apattern-universe",
        replace_existing=True,
        **job_args,
    )
    scheduler.add_job(notify.flush, "interval", minutes=15, id="apattern-flush", replace_existing=True, max_instances=1)
    scheduler.start()
    log.info("定时任务已启动（上海时间每晚 %s 扫描并发信，傍晚 %s，每周 %s）", nightly, evening, weekly)
    return scheduler
