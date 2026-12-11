"""推荐池改读价值筛选结果。刷新会跑 VALUE-SCREEN，不再走增持和研报打分。"""
from __future__ import annotations

import asyncio
from typing import Any

from app.config import SETTINGS
from app.value_screen.pipeline import as_pool, run_value_screen
from app.value_screen.store import load_latest_run


def get_cached_pool() -> dict[str, Any]:
    payload = as_pool(load_latest_run())
    payload["disclaimer"] = payload.get("disclaimer") or SETTINGS.get("disclaimer")
    return payload


async def ensure_pool(*, force: bool = False) -> dict[str, Any]:
    if not force:
        return get_cached_pool()
    run = await asyncio.to_thread(run_value_screen)
    payload = as_pool(run)
    payload["disclaimer"] = payload.get("disclaimer") or SETTINGS.get("disclaimer")
    return payload


def get_stock_detail(code: str) -> dict[str, Any] | None:
    code = str(code).zfill(6)
    run = load_latest_run() or {}
    for key in ("price_pass", "track", "shadow_price", "shadow_track"):
        for row in run.get(key) or []:
            if str(row.get("code") or "").zfill(6) == code:
                return {
                    **row,
                    "rule_version": run.get("rule_version"),
                    "trade_date": run.get("trade_date"),
                    "updated_at": run.get("run_at"),
                    "disclaimer": run.get("disclaimer") or SETTINGS.get("disclaimer"),
                }
    return None
