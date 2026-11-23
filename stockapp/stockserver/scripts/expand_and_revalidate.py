#!/usr/bin/env python3
"""扩大市值池缓存后，按冻结规则重验 7%/9% 止盈。"""
from __future__ import annotations

import asyncio
import json
import sys
from pathlib import Path

import httpx

sys.path.insert(0, str(Path(__file__).resolve().parent))

from joint_rule_search import apply_rule, collect_base, eval_combo  # noqa: E402
from validate_limitup_rules import (  # noqa: E402
    BAR_CACHE_DIR,
    FLOW_CACHE_DIR,
    HEADERS,
    fetch_flows,
    fetch_klines,
    fetch_large_cap_universe,
)

OUT = Path(__file__).resolve().parents[1] / "data" / "rule_validation" / "expanded_revalidate.json"
CONCURRENCY = 3


async def expand_cache(*, max_new: int = 500) -> dict:
    cached = {p.stem.zfill(6) for p in BAR_CACHE_DIR.glob("*.json")}
    async with httpx.AsyncClient(headers=HEADERS, timeout=30.0) as client:
        universe = await fetch_large_cap_universe(client, min_yi=100.0, pages=8)
        missing = [
            s
            for s in universe
            if str(s["code"]).zfill(6) not in cached
            and not str(s["code"]).startswith(("4", "8"))
        ]
        todo = missing[:max_new]
        print(f"universe={len(universe)} cached={len(cached)} missing={len(missing)} fetch={len(todo)}")
        sem = asyncio.Semaphore(CONCURRENCY)
        ok = 0
        fail = 0

        async def one(s: dict) -> None:
            nonlocal ok, fail
            code = str(s["code"]).zfill(6)
            async with sem:
                try:
                    await fetch_klines(client, code, limit=260)
                    await asyncio.sleep(0.12)
                    await fetch_flows(client, code, limit=160)
                    ok += 1
                    if ok % 25 == 0:
                        print(f"  fetched {ok}/{len(todo)} fail={fail}")
                except Exception as exc:  # noqa: BLE001
                    fail += 1
                    print(f"  FAIL {code} {exc}")
                await asyncio.sleep(0.08)

        await asyncio.gather(*(one(s) for s in todo))
        return {
            "universe": len(universe),
            "cached_before": len(cached),
            "fetched_ok": ok,
            "fetched_fail": fail,
            "cached_after": len(list(BAR_CACHE_DIR.glob("*.json"))),
            "flow_after": len(list(FLOW_CACHE_DIR.glob("*.json"))),
        }


def revalidate() -> dict:
    base = collect_base()
    focus = apply_rule(
        base,
        {
            "flow": 0.010,
            "vol_min": 1.1,
            "vol_max": 0,
            "up_days": 3,
            "no_pulse": True,
            "accel": False,
            "flow_pos": True,
        },
    )
    watch = apply_rule(
        base,
        {
            "flow": 0.008,
            "vol_min": 1.1,
            "vol_max": 0,
            "up_days": 3,
            "no_pulse": True,
            "accel": False,
            "flow_pos": True,
        },
    )
    old = apply_rule(
        base,
        {
            "flow": 0.005,
            "vol_min": 1.1,
            "vol_max": 0,
            "up_days": 3,
            "no_pulse": True,
            "accel": False,
            "flow_pos": True,
        },
    )
    out: dict = {
        "limitup_with_flow": len(base),
        "date_min": min((r["signal_date"] for r in base), default=None),
        "date_max": max((r["signal_date"] for r in base), default=None),
        "stocks": len({r["code"] for r in base}),
        "rows": {},
    }
    for name, rows in (("focus_1pct", focus), ("watch_0p8", watch), ("old_0p5", old)):
        out["rows"][name] = {
            "signals": len(rows),
            "tp7": eval_combo(rows, k=1.0, days=10, target=0.07),
            "tp9": eval_combo(rows, k=1.0, days=10, target=0.09),
            "tp10": eval_combo(rows, k=1.0, days=10, target=0.10),
        }
    return out


async def main() -> None:
    meta = await expand_cache(max_new=500)
    print("expand", meta)
    result = revalidate()
    payload = {"expand": meta, **result}
    OUT.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
    print(json.dumps(result, ensure_ascii=False, indent=2))
    print("wrote", OUT)


if __name__ == "__main__":
    asyncio.run(main())
