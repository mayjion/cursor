from __future__ import annotations

import logging
import threading
from datetime import datetime
from zoneinfo import ZoneInfo

from apscheduler.schedulers.background import BackgroundScheduler
from apscheduler.triggers.cron import CronTrigger

from app.apattern import notify, pipeline, service, store
from app.apattern.config import cfg

log = logging.getLogger("apattern")
_WEEKDAYS = ("mon", "tue", "wed", "thu", "fri", "sat", "sun")


def _hour_minute(spec: str) -> tuple[int, int]:
    clock = spec.strip().split()[-1]
    hour, minute = clock.split(":")
    return int(hour), int(minute)


def day_matches(spec: str, weekday: int) -> bool:
    """spec 用 cron 的星期写法，例如 mon-fri、sat。"""
    token = spec.strip().lower()
    if token in {"", "*"}:
        return True
    for part in token.split(","):
        part = part.strip()
        if "-" in part:
            start, end = part.split("-", 1)
            if _WEEKDAYS.index(start) <= weekday <= _WEEKDAYS.index(end):
                return True
        elif _WEEKDAYS.index(part) == weekday:
            return True
    return False


def selection_is_due(now: datetime, day_spec: str, hour: int, minute: int, already_ran_on: str) -> bool:
    """计划时刻已过、当天还没跑过，就要马上补跑。"""
    if already_ran_on[:10] == now.strftime("%Y-%m-%d"):
        return False
    if not day_matches(day_spec, now.weekday()):
        return False
    return (now.hour, now.minute) >= (hour, minute)


def start() -> BackgroundScheduler:
    schedule = cfg().get("schedule") or {}
    zone = ZoneInfo(str(schedule.get("timezone") or "Asia/Shanghai"))
    after_close = str(schedule.get("after_close") or "mon-fri 16:00")
    after_close_day = after_close.split()[0] if " " in after_close.strip() else "mon-fri"
    after_close_clock = _hour_minute(after_close)
    evening = _hour_minute(str(schedule.get("evening") or "18:10"))
    weekly = str(schedule.get("weekly_sync") or "sat 08:10")
    week_day = weekly.split()[0] if " " in weekly.strip() else "sat"
    week_clock = _hour_minute(weekly)

    scheduler = BackgroundScheduler(timezone=zone)
    job_args = {"misfire_grace_time": 6 * 3600, "coalesce": True, "max_instances": 1}
    def _claim_after_close() -> bool:
        day = store.now_iso()[:10]
        if store.get_meta("after_close_ran")[:10] == day:
            return False
        store.set_meta("after_close_ran", store.now_iso())
        return True

    def _after_close() -> None:
        # 先更新行情，再扫描发信。16:00 已过收盘，不放在凌晨。
        if not _claim_after_close():
            log.info("今天盘后选票已经跑过，跳过")
            if not service.bundle_already_sent():
                _publish_bundle()
            return
        failed = False
        try:
            service.guarded("after_close", lambda: service.run_cycle(False))
        except Exception:
            log.exception("盘后更新失败")
            failed = True
        try:
            result = _publish_bundle()
            log.info("每日推荐合并信 %s", result.get("push"))
        except Exception:
            log.exception("每日推荐合并信失败")
            failed = True
        if failed:
            store.set_meta("after_close_ran", "")

    def _publish_bundle() -> dict:
        return service.publish_daily_report()

    scheduler.add_job(
        _after_close,
        CronTrigger(
            day_of_week=after_close_day,
            hour=after_close_clock[0],
            minute=after_close_clock[1],
            timezone=zone,
        ),
        id="apattern-after-close",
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
    selection_at = f"{after_close_clock[0]:02d}:{after_close_clock[1]:02d}"
    evening_at = f"{evening[0]:02d}:{evening[1]:02d}"
    log.info(
        "定时任务已启动（上海时间每个交易日 %s 把个股、行业ETF、前夜赛道和估值排名合成一封每日推荐，傍晚 %s，每周 %s）",
        selection_at,
        evening_at,
        weekly,
    )
    now = datetime.now(zone)
    if selection_is_due(now, after_close_day, after_close_clock[0], after_close_clock[1], store.get_meta("after_close_ran")):
        log.info("已过 %s 且今天尚未选票，马上补跑", selection_at)
        threading.Thread(target=_after_close, name="apattern-after-close-catchup", daemon=True).start()
    return scheduler
