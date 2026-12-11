"""涨停观察榜流水线：候选 → 规则过滤 → 观察池/重点池。"""
from __future__ import annotations

import asyncio
from datetime import datetime, timezone
from typing import Any

import httpx

from app.collectors.eastmoney_kline import fetch_daily_bars
from app.collectors.limitup_pool import fetch_zt_pool_candidates
from app.config import SETTINGS, load_yaml
from app.db import store
from app.limitup.rules import five_year_percentile, is_limit_up
from app.value_screen.version import LIMITUP_VERSION, LIMITUP_MAX_PCT


def board_cfg() -> dict[str, Any]:
    return load_yaml("limitup_board.yaml")


def _cfg_public(cfg: dict[str, Any]) -> dict[str, Any]:
    return {
        "min_market_cap_yi": cfg.get("min_market_cap_yi"),
        "watch_flow_to_mcap": cfg.get("watch_flow_to_mcap"),
        "focus_flow_to_mcap": cfg.get("focus_flow_to_mcap"),
        "focus_require_vol_band": cfg.get("focus_require_vol_band"),
        "focus_vol_min": cfg.get("focus_vol_min"),
        "focus_vol_max": cfg.get("focus_vol_max"),
        "min_vol_ma_ratio": cfg.get("min_vol_ma_ratio"),
        "target_ret": cfg.get("target_ret"),
        "floor_ret": cfg.get("floor_ret"),
        "stop_loss_ret": cfg.get("stop_loss_ret"),
        "research_ret": cfg.get("research_ret"),
        "entry_mode": cfg.get("entry_mode"),
        "entry_label": cfg.get("entry_label"),
        "entry_pullback_disc": cfg.get("entry_pullback_disc"),
        "forward_days": cfg.get("forward_days"),
        "max_hold_days": cfg.get("max_hold_days"),
        "playbook": cfg.get("playbook"),
    }


def _empty_payload(cfg: dict[str, Any]) -> dict[str, Any]:
    return {
        "updated_at": None,
        "cfg": _cfg_public(cfg),
        "stats": {},
        "focus": [],
        "watch": [],
        "rejected": [],
        "disclosure": cfg.get("disclosure"),
        "playbook": cfg.get("playbook"),
        "data_policy": "public_only",
        "disclaimer": SETTINGS.get("disclaimer"),
        "empty": True,
    }


async def run_limitup_board(*, force: bool = True) -> dict[str, Any]:
    cfg = board_cfg()
    if not force:
        cached = store.load_json_meta("limitup_board")
        if cached:
            cached["disclaimer"] = SETTINGS.get("disclaimer")
            cached["empty"] = not bool(cached.get("focus") or cached.get("watch"))
            return cached

    gap = float(cfg.get("request_gap_ms") or SETTINGS.get("request_gap_ms", 200)) / 1000.0

    headers = {
        "User-Agent": "Mozilla/5.0 stockserver/0.3",
        "Referer": "https://quote.eastmoney.com/",
    }
    async with httpx.AsyncClient(headers=headers, timeout=30.0) as client:
        candidates = await fetch_zt_pool_candidates(
            client,
            pagesize=int(cfg.get("zt_pool_pagesize") or 500),
            min_market_cap_yi=0,
            exclude_bj=False,
        )

        focus: list[dict[str, Any]] = []
        watch: list[dict[str, Any]] = []
        rejected: list[dict[str, Any]] = []
        fail_reasons: dict[str, int] = {}

        for i, cand in enumerate(candidates):
            code = str(cand["code"]).zfill(6)
            name = str(cand.get("name") or code)
            if "ST" in name.upper():
                continue
            try:
                bars = await fetch_daily_bars(client, code, limit=1400)
                await asyncio.sleep(gap)
                sig_idx: int | None = None
                for j in range(len(bars) - 1, max(len(bars) - 6, -1), -1):
                    chg = float(bars[j].get("change_pct") or 0)
                    if is_limit_up(chg, code):
                        sig_idx = j
                        break
                if sig_idx is None:
                    rejected.append({"code": code, "name": name, "reason": "近端K线无涨停"})
                    fail_reasons["近端K线无涨停"] = fail_reasons.get("近端K线无涨停", 0) + 1
                    continue
                decision = five_year_percentile(bars, sig_idx)
                row = {
                    "code": code,
                    "name": name,
                    "signal_date": decision.get("signal_date"),
                    "signal_chg": cand.get("change_pct"),
                    "signal_close": decision.get("close"),
                    "pct": decision.get("pct"),
                    "bars": decision.get("bars"),
                    "reason": decision.get("reason"),
                    "rule_version": LIMITUP_VERSION,
                    "price": cand.get("price"),
                    "source": cand.get("source"),
                    "pool": "low_percentile" if decision.get("ok") else None,
                    "ok": bool(decision.get("ok")),
                }
                if decision.get("ok"):
                    focus.append(row)
                else:
                    rejected.append(row)
                    reason = str(decision.get("reason") or "未通过")
                    fail_reasons[reason] = fail_reasons.get(reason, 0) + 1
            except Exception as exc:  # noqa: BLE001
                rejected.append({"code": code, "name": name, "reason": f"fetch_error:{exc}"})
                fail_reasons["fetch_error"] = fail_reasons.get("fetch_error", 0) + 1
            if (i + 1) % 20 == 0:
                await asyncio.sleep(0.3)

    focus.sort(key=lambda r: float(r.get("pct") if r.get("pct") is not None else 999))
    watch = []

    payload = {
        "updated_at": datetime.now(timezone.utc).astimezone().isoformat(timespec="seconds"),
        "cfg": _cfg_public(cfg),
        "rule_version": LIMITUP_VERSION,
        "max_pct": LIMITUP_MAX_PCT,
        "stats": {
            "candidates": len(candidates),
            "focus_n": len(focus),
            "watch_n": 0,
            "low_percentile_n": len(focus),
            "rejected_n": len(rejected),
            "fail_reasons": fail_reasons,
        },
        "focus": focus,
        "watch": watch,
        "rejected": rejected[:80],
        "disclosure": cfg.get("disclosure"),
        "playbook": cfg.get("playbook"),
        "data_policy": "public_only",
        "disclaimer": SETTINGS.get("disclaimer"),
        "empty": not (focus or watch),
    }
    store.save_json_meta("limitup_board", payload)
    store.set_meta("last_limitup_board_at", payload["updated_at"])
    return payload
