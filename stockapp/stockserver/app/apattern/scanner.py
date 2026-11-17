"""扫描已收盘月线上的 A 形态，以及尚未金叉的两低观察名单。"""

from __future__ import annotations

import math
from typing import Any

from app.apattern import store
from app.apattern.indicators import is_golden_cross, macd_frame, passes_percentile, percentile
from app.apattern.messages import entry_message, preview_message
from app.apattern.rules import DEDUPE_MONTHS, PARAM_VERSION, add_months, months_apart

TERMINAL = {"confirmed", "rejected_pct", "deduped", "insufficient"}


def decide_status(code: str, cross_month: str, entry_known: bool, pct: float | None) -> str:
    prev = store.latest_confirmed_before(code, cross_month)
    if prev and 0 < months_apart(prev, cross_month) < DEDUPE_MONTHS:
        return "deduped"
    if not entry_known:
        return "awaiting_entry"
    if pct is None:
        return "insufficient"
    if not passes_percentile(pct):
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
    if existing and existing["status"] in TERMINAL:
        return None

    entry_month = add_months(cross_month, 1)
    found = _entry(code, entry_month)
    entry_known = found is not None
    entry_date, theoretical = found if found else ("", None)
    pct = None
    if entry_known and theoretical is not None and len(closes) >= 36:
        # 分位窗口是金叉月及其之前共 36 根月收盘，不含入场月。
        window = closes[-36:]
        pct = percentile(float(theoretical), window)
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


def scan_code(code: str, name: str, cross_month: str, scan_id: int | None) -> tuple[dict[str, Any] | None, dict[str, Any] | None]:
    if store.flag_reason(code):
        return None, None
    bars = store.month_bars(code, complete_only=True)
    if len(bars) < 36:
        return None, None
    months = [bar["month"] for bar in bars]
    closes = [float(bar["close"]) for bar in bars]
    frame = macd_frame(months, closes)
    latest = store.latest_month_bar(code)
    estimate = bool(latest and latest["month"] > cross_month and not int(latest["is_complete"]))
    price = float(latest["close"]) if estimate and latest else float(closes[-1])
    watch = _watch(code, name, cross_month, frame, price, estimate)

    matched = frame.index[frame["month"] == cross_month]
    if len(matched) != 1:
        return None, watch
    index = int(matched[0])
    if index < 35:
        return None, watch
    current = frame.iloc[index]
    prev = frame.iloc[index - 1]
    if not is_golden_cross(float(prev["dif"]), float(prev["dea"]), float(current["dif"]), float(current["dea"])):
        return None, watch
    window = closes[index - 35 : index + 1]
    preview = percentile(float(current["close"]), window)
    alert = commit_cross(
        code=code,
        name=name,
        cross_month=cross_month,
        dif=float(current["dif"]),
        dea=float(current["dea"]),
        signal_close=float(current["close"]),
        preview_pct=preview,
        months=months[: index + 1],
        closes=closes[: index + 1],
        scan_id=scan_id,
    )
    return alert, watch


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
    scan_id = store.start_scan(cross_month, source_name, PARAM_VERSION)
    alerts: list[dict[str, Any]] = []
    watches: list[dict[str, Any]] = []
    try:
        for code in codes:
            name = (names.get(code) or {}).get("name") or code
            alert, watch = scan_code(code, name, cross_month, scan_id)
            if alert:
                alerts.append(alert)
            if watch:
                watches.append(watch)
        if replace_watch:
            watches.sort(key=lambda item: (item["pct_rank"], item["code"]))
            store.replace_watch(watches)
            if watches:
                from app.apattern.messages import watch_message

                title, body = watch_message(cross_month, len(watches), watches)
                alerts.append(
                    {
                        "kind": "watch",
                        "title": title,
                        "body": body,
                        "dedupe_key": f"watch:{cross_month}",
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
    return {"scan_id": scan_id, "alerts": alerts, "watch_count": len(watches), "confirmed": confirmed}
