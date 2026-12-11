"""扫描已收盘月线上的 A 形态，以及尚未金叉的两低观察名单。"""

from __future__ import annotations

import math
from typing import Any

from app.apattern import store
from app.apattern.indicators import (
    is_approaching_cross,
    is_golden_cross,
    is_main_force_surge,
    is_pure_right_trend,
    is_right_side_bounce,
    is_short_right_trend,
    macd_frame,
    passes_percentile,
    passes_right_percentile,
    percentile,
)
from app.apattern.messages import entry_message, preview_message
from app.apattern.rules import (
    DEDUPE_MONTHS,
    LIFT_MONTHS,
    PARAM_VERSION,
    SURGE_MIN_CHG,
    add_months,
    cap_is_small,
    months_apart,
)

TERMINAL = {"confirmed", "rejected_pct", "deduped", "insufficient"}


def decide_status(code: str, cross_month: str, entry_known: bool, pct: float | None) -> str:
    prev = store.latest_confirmed_before(code, cross_month)
    if prev and 0 < months_apart(prev, cross_month) < DEDUPE_MONTHS:
        return "deduped"
    if not entry_known:
        return "awaiting_entry"
    if pct is None:
        return "insufficient"
    if not passes_right_percentile(pct):
        return "rejected_pct"
    return "confirmed"


def _entry(code: str, entry_month: str) -> tuple[str, float] | None:
    day = store.first_day_open(code, entry_month)
    if day and day.get("open"):
        return str(day["trade_date"]), float(day["open"])
    bar = store.month_bar(code, entry_month)
    if bar and bar.get("open"):
        return "", float(bar["open"])
    return None


def _watch(
    code: str,
    name: str,
    as_of: str,
    frame: Any,
    price: float,
    estimate: bool,
) -> dict[str, Any] | None:
    if frame.iloc[-1]["month"] != as_of:
        return None
    last = frame.iloc[-1]
    if not math.isfinite(last["dif"]) or not math.isfinite(last["dea"]):
        return None
    if float(last["dif"]) > 0 or float(last["dif"]) > float(last["dea"]):
        return None
    closes = frame["close"].tolist()
    if estimate:
        if len(closes) < 36:
            return None
        prior = closes[-36:]
    else:
        if len(closes) < 37:
            return None
        prior = closes[-37:-1]
        price = float(last["close"])
    pct = percentile(price, prior)
    if not passes_percentile(pct):
        return None
    return {
        "code": code,
        "name": name,
        "as_of_month": as_of,
        "dif": float(last["dif"]),
        "dea": float(last["dea"]),
        "pct_rank": pct,
        "price": price,
        "is_estimate": estimate,
    }


def commit_cross(
    *,
    code: str,
    name: str,
    cross_month: str,
    dif: float,
    dea: float,
    signal_close: float,
    preview_pct: float | None,
    months: list[str],
    closes: list[float],
    scan_id: int | None,
) -> dict[str, Any] | None:
    """写入信号。只有新的待确认或新的入场提醒才返回通知。"""
    existing = store.get_signal(code, cross_month)
    entry_month = add_months(cross_month, 1)
    found = _entry(code, entry_month)
    entry_known = found is not None
    entry_date, theoretical = found if found else ("", None)
    pct = None
    if entry_known and theoretical is not None and len(closes) >= 36:
        # 分位窗口是金叉月及其之前共 36 根月收盘，不含入场月。
        window = closes[-36:]
        pct = percentile(float(theoretical), window)
    if existing and existing["status"] in TERMINAL and not (
        existing["status"] == "rejected_pct" and passes_right_percentile(pct if pct is not None else preview_pct)
    ):
        return None
    status = decide_status(code, cross_month, entry_known, pct)
    fields = {
        "code": code,
        "name": name,
        "cross_month": cross_month,
        "dif": dif,
        "dea": dea,
        "preview_pct": preview_pct,
        "pct_rank": pct,
        "signal_close": signal_close,
        "entry_month": entry_month,
        "entry_date": entry_date,
        "theoretical_entry": theoretical,
        "status": status,
        "note": "",
        "scan_id": scan_id,
    }
    if existing:
        if existing["status"] == status:
            return None
        store.update_signal(int(existing["id"]), **{k: v for k, v in fields.items() if k not in {"code", "cross_month"}})
        signal_id = int(existing["id"])
    else:
        signal_id = store.insert_signal(fields)
        if signal_id is None:
            return None
    store.save_snapshot(signal_id, months, closes, PARAM_VERSION)
    row = store.get_signal_by_id(signal_id) or fields
    if status == "awaiting_entry":
        title, body = preview_message(row)
        return {"kind": "preview", "title": title, "body": body, "dedupe_key": f"preview:{code}:{cross_month}"}
    if status == "confirmed":
        title, body = entry_message(row)
        return {"kind": "entry", "title": title, "body": body, "dedupe_key": f"entry:{code}:{cross_month}"}
    return None


def _row_at(frame: Any, month: str) -> tuple[int, Any, Any] | None:
    matched = frame.index[frame["month"] == month]
    if len(matched) != 1:
        return None
    index = int(matched[0])
    if index < 1:
        return None
    return index, frame.iloc[index], frame.iloc[index - 1]


def _turned_up(closes: list[float], index: int) -> bool:
    start = index - (LIFT_MONTHS - 1)
    if index < 1 or start < 0:
        return False
    return is_right_side_bounce(float(closes[index]), float(closes[index - 1]), closes[start : index + 1])


def still_fresh(code: str, month: str) -> bool:
    """这只股票在指定月是否满足右侧、底部刚抬头的金叉。"""
    bars = store.month_bars(code, complete_only=True)
    if len(bars) < 36:
        return False
    months = [bar["month"] for bar in bars]
    closes = [float(bar["close"]) for bar in bars]
    located = _row_at(macd_frame(months, closes), month)
    if located is None:
        return False
    index, current, prev = located
    if index < 35 or not _turned_up(closes, index):
        return False
    if not is_golden_cross(float(prev["dif"]), float(prev["dea"]), float(current["dif"]), float(current["dea"])):
        return False
    preview = percentile(float(current["close"]), closes[index - 35 : index + 1])
    return passes_right_percentile(preview)


def scan_code(
    code: str, name: str, cross_month: str, scan_id: int | None
) -> tuple[list[dict[str, Any]], dict[str, Any] | None, dict[str, Any] | None]:
    """返回当月刚抬头的金叉提醒、两低观察，以及已经抬头但还没金叉的票。"""
    if store.flag_reason(code):
        return [], None, None
    bars = store.month_bars(code, complete_only=True)
    if len(bars) < 36:
        return [], None, None
    months = [bar["month"] for bar in bars]
    closes = [float(bar["close"]) for bar in bars]
    frame = macd_frame(months, closes)
    latest = store.latest_month_bar(code)
    estimate = bool(latest and latest["month"] > cross_month and not int(latest["is_complete"]))
    price = float(latest["close"]) if estimate and latest else float(closes[-1])
    watch = _watch(code, name, cross_month, frame, price, estimate)

    alerts: list[dict[str, Any]] = []
    near = None
    current_bar = _row_at(frame, cross_month)
    if current_bar is not None:
        index, current, prev = current_bar
        dif, dea = float(current["dif"]), float(current["dea"])
        prev_dif, prev_dea = float(prev["dif"]), float(prev["dea"])
        turned = _turned_up(closes, index)
        crossed = is_golden_cross(prev_dif, prev_dea, dif, dea)
        if index >= 35 and crossed and turned:
            window = closes[index - 35 : index + 1]
            preview = percentile(float(current["close"]), window)
            if passes_right_percentile(preview):
                alert = commit_cross(
                    code=code,
                    name=name,
                    cross_month=cross_month,
                    dif=dif,
                    dea=dea,
                    signal_close=float(current["close"]),
                    preview_pct=preview,
                    months=months[: index + 1],
                    closes=closes[: index + 1],
                    scan_id=scan_id,
                )
                latest_month = store.get_meta("last_complete_month") or cross_month
                if alert and cross_month == latest_month:
                    alerts.append(alert)
        if turned and not crossed and is_approaching_cross(prev_dif, prev_dea, dif, dea) and index >= 36:
            pct = percentile(float(current["close"]), closes[index - 36 : index])
            if passes_right_percentile(pct):
                near = {
                    "code": code,
                    "name": name,
                    "cross_month": cross_month,
                    "dif": dif,
                    "dea": dea,
                    "pct_rank": pct,
                }
    return alerts, watch, near


def scan_market(cross_month: str, source_name: str, replace_watch: bool) -> dict[str, Any]:
    blocked = store.get_meta("scan_blocked")
    if blocked:
        raise RuntimeError(blocked)
    names = store.stock_map()
    active = set(store.active_codes())
    codes = [
        code
        for code in store.codes_with_history(36)
        if code in active or (names.get(code) or {}).get("status", "listed") != "absent"
    ]
    caps = _ensure_caps()
    scan_id = store.start_scan(cross_month, source_name, PARAM_VERSION)
    alerts: list[dict[str, Any]] = []
    watches: list[dict[str, Any]] = []
    nears: list[dict[str, Any]] = []
    try:
        for code in codes:
            name = (names.get(code) or {}).get("name") or code
            found, watch, near = scan_code(code, name, cross_month, scan_id)
            if cap_is_small(caps.get(code)):
                continue
            alerts.extend(found)
            if watch:
                watches.append(watch)
            if near:
                nears.append(near)
        if replace_watch:
            watches.sort(key=lambda item: (item["pct_rank"], item["code"]))
            store.replace_watch(watches)
            if nears:
                from app.apattern.messages import near_message

                nears.sort(key=lambda item: (item.get("pct_rank") or 0, item["code"]))
                title, body = near_message(cross_month, nears)
                alerts.append(
                    {
                        "kind": "near",
                        "title": title,
                        "body": body,
                        "dedupe_key": f"near:{cross_month}:right50",
                    }
                )
        confirmed = store.count_signals("confirmed")
        store.finish_scan(
            scan_id,
            stock_count=len(codes),
            signal_count=len(alerts),
            watch_count=len(watches) if replace_watch else store.watch_count(),
            status="ok",
            error="",
        )
        store.set_meta("last_scan_month", cross_month)
        store.set_meta("last_scan_at", store.now_iso())
        store.set_meta("last_error", "")
    except Exception as exc:
        store.finish_scan(scan_id, status="failed", error=str(exc)[:400])
        raise
    return {
        "scan_id": scan_id,
        "alerts": alerts,
        "watch_count": len(watches),
        "confirmed": confirmed,
        "nears": nears,
    }


def _blocked_name(name: str) -> bool:
    text = name.strip()
    return text.startswith(("*ST", "ST", "退"))


def right_side_picks() -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    """用已入库日线分成纯右侧和短线右侧。总市值低于 50 亿、ST 和退市的不进名单。"""
    names = store.stock_map()
    caps = store.market_cap_map()
    series = store.day_series()
    newest = max((bars[-1]["trade_date"] for bars in series.values() if bars), default="")
    pure: list[dict[str, Any]] = []
    short: list[dict[str, Any]] = []
    for code, bars in series.items():
        if not bars or (newest and str(bars[-1]["trade_date"]) != newest):
            continue
        info = names.get(code) or {}
        if info.get("status") == "absent":
            continue
        name = str(info.get("name") or code)
        cap = caps.get(code)
        if cap is None or cap_is_small(cap) or _blocked_name(name) or store.flag_reason(code):
            continue
        closes = [float(bar["close"]) for bar in bars]
        volumes = [float(bar["volume"] or 0) for bar in bars]
        if is_pure_right_trend(closes):
            pure.append(
                {
                    "code": code,
                    "name": name,
                    "cap": float(caps.get(code) or 0),
                    "gain": closes[-1] / closes[-61] - 1.0,
                    "gain_days": 60,
                }
            )
            continue
        if is_short_right_trend(closes, volumes):
            short.append(
                {
                    "code": code,
                    "name": name,
                    "cap": float(caps.get(code) or 0),
                    "gain": closes[-1] / closes[-6] - 1.0,
                    "gain_days": 5,
                }
            )
    pure.sort(key=lambda row: (-float(row["cap"]), row["code"]))
    short.sort(key=lambda row: (-float(row["gain"]), row["code"]))
    return pure, short


def main_force_picks() -> list[dict[str, Any]]:
    """最新交易日大涨、并且主力净流入明显。北交所、ST、退市和总市值低于 50 亿的不进名单。"""
    from app.apattern.sources import fetch_main_flows

    names = store.stock_map()
    caps = store.market_cap_map()
    series = store.day_series()
    newest = max((bars[-1]["trade_date"] for bars in series.values() if bars), default="")
    candidates: list[tuple[str, str, float, float]] = []
    for code, bars in series.items():
        if len(bars) < 2 or not newest or str(bars[-1]["trade_date"]) != newest:
            continue
        info = names.get(code) or {}
        if info.get("status") == "absent" or code.startswith(("4", "8", "92")):
            continue
        name = str(info.get("name") or code)
        cap = caps.get(code)
        if cap is None or cap_is_small(cap) or _blocked_name(name) or store.flag_reason(code):
            continue
        close = float(bars[-1]["close"] or 0)
        prev = float(bars[-2]["close"] or 0)
        if prev <= 0 or close <= 0:
            continue
        change = close / prev - 1.0
        if change < SURGE_MIN_CHG:
            continue
        candidates.append((code, name, float(cap), change))
    picked: list[dict[str, Any]] = []
    flows = fetch_main_flows([code for code, _name, _cap, _change in candidates], newest)
    for code, name, cap, change in candidates:
        flow = flows.get(code)
        if not flow or str(flow.get("date") or "") != newest:
            continue
        flow_yi = float(flow["flow_yi"])
        flow_to_cap = flow_yi / cap if cap else 0.0
        if not is_main_force_surge(change, float(flow["flow_ratio"]), flow_to_cap):
            continue
        picked.append({"code": code, "name": name, "cap": cap, "change": change})
    picked.sort(key=lambda item: (-float(item["change"]), item["code"]))
    return picked


def _ensure_caps() -> dict[str, float]:
    today = store.now_iso()[:10]
    cached = store.market_cap_map()
    if store.get_meta("market_cap_at")[:10] == today and cached:
        return cached
    try:
        from app.apattern.sources import fetch_market_caps

        fresh = fetch_market_caps(store.list_stock_codes())
    except Exception as exc:  # noqa: BLE001
        fresh = {}
        store.set_meta("last_error", f"总市值更新失败：{exc}"[:400])
    if fresh:
        store.set_market_caps(fresh)
        store.set_meta("market_cap_at", store.now_iso())
        cached.update(fresh)
    return cached
