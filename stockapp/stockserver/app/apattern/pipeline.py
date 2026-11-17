"""股票池与月线增量更新。失败重试、断点记在 sync_state，校验不过的股票不参与信号。"""

from __future__ import annotations

import logging
import time
from typing import Any

from app.apattern import store
from app.apattern.calendar_util import last_complete_month, shanghai_now
from app.apattern.config import data_cfg
from app.apattern.rules import add_months, months_apart
from app.apattern.sources import BarSource, open_source, sane_ohlc

log = logging.getLogger("apattern")


def _gap() -> float:
    return max(0.0, float(data_cfg().get("request_gap_ms") or 250) / 1000.0)


def _history_start(code: str) -> str:
    last = store.sync_until(code)
    if last:
        return add_months(last, -1) + "-01"
    stocks = store.stock_map()
    listed = (stocks.get(code) or {}).get("list_date") or ""
    configured = str(data_cfg().get("history_start") or "2005-01-01")
    if listed and listed > configured:
        return listed
    return configured


def validate_months(bars: list[dict[str, Any]]) -> str:
    if not bars:
        return ""
    flags = {str(bar.get("adjust_flag") or "") for bar in bars}
    if flags - {"qfq"}:
        return "复权方式不是前复权"
    months = [str(bar["month"]) for bar in bars]
    if months != sorted(set(months)):
        return "月份重复或未按时间排序"
    for prev, nxt in zip(months, months[1:]):
        if months_apart(prev, nxt) > 4:
            return f"{prev} 到 {nxt} 中断超过 4 个月"
    for bar in bars:
        try:
            ok = sane_ohlc(float(bar["open"]), float(bar["high"]), float(bar["low"]), float(bar["close"]))
        except (TypeError, ValueError):
            ok = False
        if not ok:
            return f"{bar['month']} 的 OHLC 无效"
    return ""


def _trade_window() -> tuple[str, str]:
    now = shanghai_now()
    start = now.strftime("%Y-%m-01")
    end = add_months(now.strftime("%Y-%m"), 2) + "-01"
    return start, end


def refresh_codes(codes: list[str], src: BarSource | None = None, daily: bool = False) -> dict[str, Any]:
    own = src is None
    holder: dict[str, BarSource] = {"src": src or open_source()}
    store.set_meta("data_source", holder["src"].name)
    failures: list[str] = []
    updated = 0
    gap = _gap()
    consecutive = 0
    try:
        total = len(codes)
        for index, code in enumerate(codes, start=1):
            start = _history_start(code)
            try:
                bars = holder["src"].monthly_bars(code, start)
                store.upsert_month_bars(code, bars)
                if daily:
                    day_start = add_months(shanghai_now().strftime("%Y-%m"), -2) + "-01"
                    store.upsert_day_bars(code, holder["src"].daily_bars(code, day_start))
                updated += 1
                consecutive = 0
                time.sleep(gap)
            except Exception as exc:  # noqa: BLE001
                consecutive += 1
                failures.append(code)
                message = str(exc)[:300]
                log.warning("行情失败 %s：%s", code, message)
                store.mark_sync_error(code, message)
                store.set_code_flag(code, False, message)
                time.sleep(min(20.0, gap * (2 ** min(consecutive, 4))))
                if consecutive >= 12 and own:
                    log.warning("连续失败，重新连接数据源")
                    try:
                        holder["src"].close()
                    except Exception:  # noqa: BLE001
                        pass
                    time.sleep(3)
                    holder["src"] = open_source()
                    store.set_meta("data_source", holder["src"].name)
                    consecutive = 0
            if index == 1 or index % 20 == 0 or index == total:
                store.set_meta("job_progress", f"行情 {index}/{total} {code}")
        start, end = _trade_window()
        try:
            dates = holder["src"].trade_dates(start, end)
        except Exception as exc:  # noqa: BLE001
            log.warning("交易日历获取失败，按自然月判断收盘：%s", exc)
            dates = []
    finally:
        if own:
            holder["src"].close()

    complete = last_complete_month(trade_dates=dates)
    store.set_meta("last_complete_month", complete)
    store.set_complete_until(complete)
    bad = 0
    for code in codes:
        if code in failures:
            bad += 1
            continue
        reason = validate_months(store.month_bars(code))
        store.set_code_flag(code, reason == "", reason)
        if reason:
            bad += 1
    attempts = len(codes)
    blocked = ""
    if attempts >= 20 and bad / attempts > 0.3:
        blocked = f"本轮 {bad}/{attempts} 只股票行情或校验失败，已停止信号计算"
        store.set_meta("scan_blocked", blocked)
    elif attempts >= 20:
        store.set_meta("scan_blocked", "")
    store.set_meta("job_progress", f"行情完成 {updated}/{attempts}")
    return {
        "source": store.get_meta("data_source"),
        "updated": updated,
        "failed": len(failures),
        "checked": attempts,
        "blocked": blocked,
        "complete_month": complete,
    }


def sync_universe() -> dict[str, Any]:
    src = open_source()
    store.set_meta("data_source", src.name)
    try:
        stocks = src.list_stocks()
    finally:
        src.close()
    if not stocks:
        raise RuntimeError("股票池为空，没有写入")
    store.upsert_stocks(stocks)
    missing = store.mark_missing_listed([item["code"] for item in stocks])
    store.set_meta("universe_at", store.now_iso())
    listed = sum(1 for item in stocks if item.get("status") == "listed")
    return {"count": len(stocks), "listed": listed, "marked_absent": missing, "source": src.name}


def backfill(limit: int = 0, codes: list[str] | None = None, daily_for: list[str] | None = None) -> dict[str, Any]:
    requested = [code.strip() for code in (codes or []) if code.strip()]
    try:
        info = sync_universe()
        log.info("股票池 %s 只", info["count"])
    except Exception as exc:  # noqa: BLE001
        log.warning("股票池同步失败，继续用已有名单：%s", exc)
    if requested:
        selected = requested
    else:
        active = set(store.active_codes())
        selected = [
            code
            for code, row in store.stock_map().items()
            if row.get("status") == "listed" or code in active
        ]
        selected.sort()
    if not selected:
        raise RuntimeError("没有可更新的股票")
    if limit > 0:
        selected = selected[:limit]
    known = store.stock_map()
    missing = [code for code in selected if code not in known]
    if missing:
        store.upsert_stocks([{"code": code, "name": code, "status": "listed"} for code in missing])
    # 持仓和待确认信号即使不在 limit 里也要更新，避免漏掉止损。
    for code in store.active_codes():
        if code not in selected:
            selected.append(code)
    result = refresh_codes(selected, daily=False)
    if limit <= 0 and not codes and not result["blocked"]:
        store.set_meta("allow_auto_scan", "1")
    extra = [code for code in (daily_for or []) if code]
    if extra:
        src = open_source()
        try:
            refresh_codes(extra, src=src, daily=True)
        finally:
            src.close()
    return result
