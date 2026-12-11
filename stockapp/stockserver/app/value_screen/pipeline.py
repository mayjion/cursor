"""把本地库跑成当日名单。"""
from __future__ import annotations

import logging
from collections import Counter
from datetime import datetime
from typing import Any

from app.value_screen import store
from app.value_screen.gates import (
    BUCKET_PRICE,
    BUCKET_TRACK,
    evaluate,
    expected_interim,
)
from app.value_screen.sync import finalize_year, session_date, sync_interim, sync_local
from app.value_screen.version import PUSH_LIMIT, RULE_VERSION, TEMPLATES

log = logging.getLogger("value_screen")

DISCLAIMER = "通过 = 未发现框架内硬伤，不代表值得买入。仅供个人研究，不构成投资建议。"


def _yield_pct(row: dict[str, Any], *, rank: bool = False) -> float | None:
    numbers = ((row.get("gates") or {}).get("price") or {}).get("numbers") or {}
    value = numbers.get("yield_pct")
    if isinstance(value, (int, float)):
        return float(value)
    if rank:
        return None
    center = numbers.get("center_yield")
    if isinstance(center, (int, float)):
        return float(center)
    return None


def select_push(rows: list[dict[str, Any]], limit: int = PUSH_LIMIT) -> list[dict[str, Any]]:
    """价格也过优先，其次按业主盈余收益率从高到低，每天最多 limit 只。"""

    def sort_key(row: dict[str, Any]) -> tuple[int, float, str]:
        earned = _yield_pct(row, rank=True)
        return (
            0 if row.get("bucket") == BUCKET_PRICE else 1,
            -(earned if earned is not None else -1.0e12),
            str(row.get("code") or ""),
        )

    return sorted(rows, key=sort_key)[:limit]


def _notice(push: list[dict[str, Any]], passed: int, priced: int, trade_date: str) -> str:
    lines = [
        (
            f"今日推送 {len(push)} 只，上限 {PUSH_LIMIT}。"
            f"框架通过 {passed} 只，其中价格也过 {priced} 只。"
        ),
        f"规则 {RULE_VERSION}。价格用 {trade_date} 收盘。{DISCLAIMER}",
    ]
    for row in push:
        earned = _yield_pct(row)
        text = f" {earned:.2f}%" if earned is not None else ""
        lines.append(f"{row.get('code')} {row.get('name')} {row.get('template') or ''} {row.get('bucket')}{text}")
    return "\n".join(lines)


def _brief(row: dict[str, Any]) -> dict[str, Any]:
    gates = {
        name: {"status": gate.get("status"), "detail": gate.get("detail"), "numbers": gate.get("numbers") or {}}
        for name, gate in (row.get("gates") or {}).items()
    }
    return {
        "code": row.get("code"),
        "name": row.get("name"),
        "industry": row.get("industry"),
        "template": row.get("template"),
        "bucket": row.get("bucket"),
        "moat": row.get("moat") or [],
        "gates": gates,
    }


def run_value_screen(*, now: datetime | None = None, sync: bool = True) -> dict[str, Any]:
    moment = now or datetime.now()
    synced: dict[str, Any] = {}
    if sync:
        synced = sync_local(now=moment)
    trade_date = str(synced.get("trade_date") or session_date(moment))
    quotes = store.load_quotes(trade_date) or {}
    bond, bond_date = store.load_bond()
    if synced.get("bond") is not None:
        bond = synced.get("bond")
        bond_date = str(synced.get("bond_date") or bond_date)
    circle = store.load_circle()
    open_circle = set(TEMPLATES)
    try:
        interim_book = sync_interim(trade_date)
    except Exception as exc:  # noqa: BLE001
        log.warning("季报拉取失败，沿用本地：%s", exc)
        interim_book = store.load_interim()
    interim_stocks = interim_book.get("stocks") or {}
    interim_period = expected_interim(trade_date)
    counts: Counter[str] = Counter()
    shadow_counts: Counter[str] = Counter()
    track: list[dict[str, Any]] = []
    price_pass: list[dict[str, Any]] = []
    shadow_track: list[dict[str, Any]] = []
    shadow_price: list[dict[str, Any]] = []
    seen = 0
    for stock in store.iter_financials():
        code = str(stock.get("code") or "")
        quote = quotes.get(code)
        if quote is None:
            continue
        for row in (stock.get("years") or {}).values():
            finalize_year(row)
        interim = interim_stocks.get(code) or {}
        official = evaluate(stock, quote, bond, bond_date, trade_date, circle, interim)
        shadow = (
            official
            if circle == open_circle
            else evaluate(stock, quote, bond, bond_date, trade_date, open_circle, interim)
        )
        counts[official["bucket"]] += 1
        shadow_counts[shadow["bucket"]] += 1
        seen += 1
        if official["bucket"] == BUCKET_TRACK:
            track.append(_brief(official))
        elif official["bucket"] == BUCKET_PRICE:
            price_pass.append(_brief(official))
        if shadow["bucket"] == BUCKET_TRACK:
            shadow_track.append(_brief(shadow))
        elif shadow["bucket"] == BUCKET_PRICE:
            shadow_price.append(_brief(shadow))
    track.sort(key=lambda item: item["code"])
    price_pass.sort(key=lambda item: item["code"])
    shadow_track.sort(key=lambda item: item["code"])
    shadow_price.sort(key=lambda item: item["code"])
    push = select_push(price_pass + track)
    payload = {
        "rule_version": RULE_VERSION,
        "run_at": moment.strftime("%Y-%m-%d %H:%M:%S"),
        "trade_date": trade_date,
        "interim_period": interim_period,
        "bond_yield_pct": bond,
        "bond_date": bond_date,
        "circle": sorted(circle),
        "universe": seen,
        "counts": dict(counts),
        "shadow_counts": dict(shadow_counts),
        "track": track,
        "price_pass": price_pass,
        "push": push,
        "push_limit": PUSH_LIMIT,
        "shadow_track_n": len(shadow_track),
        "shadow_price_n": len(shadow_price),
        "shadow_price": shadow_price[:80],
        "shadow_track": shadow_track[:80],
        "disclaimer": DISCLAIMER,
        "notice": _notice(push, len(track) + len(price_pass), len(price_pass), trade_date),
    }
    store.save_run(moment.date().isoformat(), payload)
    log.info(payload["notice"])
    log.info("分栏 %s；若能力圈全开 %s", dict(counts), dict(shadow_counts))
    return payload


def as_pool(run: dict[str, Any] | None) -> dict[str, Any]:
    """给现有推荐接口用的形状。跟踪名单仍只含能力圈内通过的股票。"""
    if not run:
        return {
            "rule_version": RULE_VERSION,
            "updated_at": None,
            "pool": [],
            "empty": True,
            "stats": {},
            "disclaimer": DISCLAIMER,
        }
    pool: list[dict[str, Any]] = []
    pushed = run.get("push")
    if not isinstance(pushed, list):
        pushed = select_push(list(run.get("price_pass") or []) + list(run.get("track") or []))
    for row in pushed:
        price = ((row.get("gates") or {}).get("price") or {})
        numbers = price.get("numbers") or {}
        pool.append(
            {
                "code": row.get("code"),
                "name": row.get("name"),
                "industry": row.get("template") or row.get("industry"),
                "bucket": row.get("bucket"),
                "template": row.get("template"),
                "moat": row.get("moat") or [],
                "yield_pct": numbers.get("yield_pct"),
                "pb": numbers.get("pb"),
                "score": 80 if row.get("bucket") == BUCKET_PRICE else 60,
                "gates": row.get("gates"),
            }
        )
    return {
        "rule_version": run.get("rule_version") or RULE_VERSION,
        "updated_at": run.get("run_at"),
        "trade_date": run.get("trade_date"),
        "bond_yield_pct": run.get("bond_yield_pct"),
        "bond_date": run.get("bond_date"),
        "circle": run.get("circle") or [],
        "stats": {"counts": run.get("counts"), "shadow_counts": run.get("shadow_counts"), "universe": run.get("universe")},
        "pool": pool,
        "track": run.get("track") or [],
        "price_pass": run.get("price_pass") or [],
        "notice": run.get("notice"),
        "disclaimer": run.get("disclaimer") or DISCLAIMER,
        "empty": not pool,
    }
