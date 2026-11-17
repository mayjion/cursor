from __future__ import annotations

from datetime import datetime
from zoneinfo import ZoneInfo

from app.apattern.rules import add_months

_SHANGHAI = ZoneInfo("Asia/Shanghai")


def shanghai_now(now: datetime | None = None) -> datetime:
    current = now or datetime.now(_SHANGHAI)
    if current.tzinfo is None:
        return current.replace(tzinfo=_SHANGHAI)
    return current.astimezone(_SHANGHAI)


def last_complete_month(now: datetime | None = None, trade_dates: list[str] | None = None) -> str:
    """上一根已经走完的月线。

    默认取上一个自然月：进入新月的早上再扫，避免把没走完的月当成信号。
    只有交易日历里能看到「今天之后没有交易日」，并且已经过了 15:10，才把本月视为已收盘。
    """
    current = shanghai_now(now)
    month = current.strftime("%Y-%m")
    today = current.date().isoformat()
    dates = trade_dates or []
    if dates and any(item > today for item in dates):
        month_days = sorted(item for item in dates if item.startswith(month))
        if month_days and month_days[-1] == today and (current.hour, current.minute) >= (15, 10):
            return month
    return add_months(month, -1)


def parse_clock_span(spec: str) -> tuple[tuple[int, int], tuple[int, int]] | None:
    text = (spec or "").strip()
    if "-" not in text:
        return None
    left, right = text.split("-", 1)
    try:
        sh, sm = (int(part) for part in left.split(":"))
        eh, em = (int(part) for part in right.split(":"))
    except ValueError:
        return None
    return (sh, sm), (eh, em)


def quiet_until(now: datetime | None, spec: str) -> datetime | None:
    """若处于免打扰时段，返回该时段结束的时间；否则返回 None。"""
    span = parse_clock_span(spec)
    if span is None:
        return None
    current = shanghai_now(now)
    (sh, sm), (eh, em) = span
    minutes = current.hour * 60 + current.minute
    start = sh * 60 + sm
    end = eh * 60 + em
    if start == end:
        return None
    if start < end:
        inside = start <= minutes < end
        end_day = current
    else:
        inside = minutes >= start or minutes < end
        end_day = current
        if minutes >= start:
            from datetime import timedelta

            end_day = current + timedelta(days=1)
    if not inside:
        return None
    return end_day.replace(hour=eh, minute=em, second=0, microsecond=0)
