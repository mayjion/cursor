"""股票池与月线增量更新。失败重试、断点记在 sync_state，校验不过的股票不参与信号。"""

from __future__ import annotations

import logging
import time
from concurrent.futures import ThreadPoolExecutor, as_completed
from typing import Any

from app.apattern import store
from app.apattern.calendar_util import last_complete_month, shanghai_now
from app.apattern.config import data_cfg
from app.apattern.rules import MIN_MARKET_CAP_YI, add_months, months_apart
from app.apattern.sources import BarSource, EastmoneySource, TencentSource, open_source, sane_ohlc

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


def choose_bars(groups: list[list[dict[str, Any]]]) -> list[dict[str, Any]]:
    """优先用校验通过的序列；都有缺口时保留最长的一份，避免一个源失败就把股票丢掉。"""
    nonempty = [bars for bars in groups if bars]
    if not nonempty:
        return []
    valid = [bars for bars in nonempty if validate_months(bars) == ""]
    return max(valid or nonempty, key=len)


def _fallback_sources(primary_name: str) -> list[BarSource]:
    opened: list[BarSource] = []
    for cls in (EastmoneySource, TencentSource):
        if cls.name == primary_name:
            continue
        try:
            opened.append(cls())
        except Exception as exc:  # noqa: BLE001
            log.warning("备用源 %s 打不开：%s", cls.name, exc)
    return opened


def _bars_with_fallback(
    primary: BarSource,
    backups: list[BarSource],
    code: str,
    start: str,
    *,
    daily: bool,
) -> list[dict[str, Any]]:
    groups: list[list[dict[str, Any]]] = []
    errors: list[str] = []

    def _pull(src: BarSource) -> None:
        try:
            groups.append(src.daily_bars(code, start) if daily else src.monthly_bars(code, start))
        except Exception as exc:  # noqa: BLE001
            errors.append(f"{src.name}: {exc}")

    _pull(primary)
    chosen = choose_bars(groups)
    if not daily and chosen and validate_months(chosen) == "" and len(chosen) >= 36:
        return chosen
    if daily and chosen:
        return chosen
    for src in backups:
        _pull(src)
        chosen = choose_bars(groups)
        if not daily and chosen and validate_months(chosen) == "" and len(chosen) >= 36:
            if any(str(bar.get("source")) != primary.name for bar in chosen):
                log.info("月线改用备用源 %s %s", chosen[-1].get("source"), code)
            return chosen
        if daily and chosen:
            return chosen
    if chosen:
        return chosen
    raise RuntimeError("；".join(errors) or "行情为空")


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
    backups = _fallback_sources(holder["src"].name)
    try:
        total = len(codes)
        for index, code in enumerate(codes, start=1):
            start = _history_start(code)
            try:
                bars = _bars_with_fallback(holder["src"], backups, code, start, daily=False)
                store.upsert_month_bars(code, bars)
                if daily:
                    day_start = add_months(shanghai_now().strftime("%Y-%m"), -2) + "-01"
                    day_bars = _bars_with_fallback(holder["src"], backups, code, day_start, daily=True)
                    store.upsert_day_bars(code, day_bars)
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
                    for src in backups:
                        try:
                            src.close()
                        except Exception:  # noqa: BLE001
                            pass
                    time.sleep(3)
                    holder["src"] = open_source()
                    backups = _fallback_sources(holder["src"].name)
                    store.set_meta("data_source", holder["src"].name)
                    consecutive = 0
            if index == 1 or index % 20 == 0 or index == total:
                store.set_meta("job_progress", f"行情 {index}/{total} {code}")
        start, end = _trade_window()
        dates = []
        for src in (holder["src"], *backups):
            try:
                dates = src.trade_dates(start, end)
            except Exception as exc:  # noqa: BLE001
                log.warning("交易日历获取失败 %s：%s", src.name, exc)
                dates = []
            if dates:
                break
    finally:
        for src in backups:
            try:
                src.close()
            except Exception:  # noqa: BLE001
                pass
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
    sources: list[BarSource] = [open_source()]
    if sources[0].name != "eastmoney":
        try:
            sources.append(EastmoneySource())
        except Exception as exc:  # noqa: BLE001
            log.warning("东财股票池不可用：%s", exc)
    stocks: list[dict[str, Any]] = []
    used = sources[0].name
    last_error = ""
    try:
        for src in sources:
            try:
                found = src.list_stocks()
            except Exception as exc:  # noqa: BLE001
                last_error = str(exc)
                log.warning("股票池失败 %s：%s", src.name, exc)
                continue
            if found:
                stocks = found
                used = src.name
                break
    finally:
        for src in sources:
            try:
                src.close()
            except Exception:  # noqa: BLE001
                pass
    if not stocks:
        raise RuntimeError(last_error or "股票池为空，没有写入")
    store.set_meta("data_source", used)
    store.upsert_stocks(stocks)
    missing = store.mark_missing_listed([item["code"] for item in stocks])
    store.set_meta("universe_at", store.now_iso())
    listed = sum(1 for item in stocks if item.get("status") == "listed")
    return {"count": len(stocks), "listed": listed, "marked_absent": missing, "source": used}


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


def _recent_day_codes() -> list[str]:
    names = store.stock_map()
    caps = store.market_cap_map()
    codes = []
    for code, cap in caps.items():
        if cap < MIN_MARKET_CAP_YI:
            continue
        info = names.get(code) or {}
        if info.get("status") == "absent":
            continue
        name = str(info.get("name") or "")
        if name.startswith(("*ST", "ST", "退")):
            continue
        codes.append(code)
    return codes


def _fetch_recent_days(code: str) -> tuple[str, list[dict[str, Any]] | None]:
    last_error = ""
    for attempt in range(2):
        src = TencentSource()
        try:
            return code, src.daily_bars(code, "2020-01-01")
        except Exception as exc:  # noqa: BLE001
            last_error = str(exc)
            time.sleep(0.4 * (attempt + 1))
        finally:
            src.close()
    log.info("日线失败 %s：%s", code, last_error[:180])
    return code, None


def _probe_latest_day() -> str:
    src = TencentSource()
    try:
        probe = src.daily_bars("000001", "2020-01-01")
    except Exception as exc:  # noqa: BLE001
        log.warning("日线日历失败，沿用已入库日线：%s", exc)
        return ""
    finally:
        src.close()
    return str(probe[-1]["trade_date"]) if probe else ""


def ensure_recent_days() -> dict[str, Any]:
    """大市值股票的近 80 根日线。已经覆盖到最新交易日，或日历暂时拿不到，就不再下载。"""
    codes = _recent_day_codes()
    cached = store.latest_day_date()
    if not codes:
        return {"codes": 0, "updated": 0, "skipped": True, "day": cached}
    latest = _probe_latest_day()
    if not latest or cached >= latest:
        return {"codes": len(codes), "updated": 0, "skipped": True, "day": latest or cached}
    updated = 0
    with ThreadPoolExecutor(max_workers=4) as pool:
        futures = [pool.submit(_fetch_recent_days, code) for code in codes]
        for future in as_completed(futures):
            code, bars = future.result()
            if bars:
                store.upsert_day_bars(code, bars)
                updated += 1
    return {"codes": len(codes), "updated": updated, "skipped": False, "day": latest or store.latest_day_date()}
