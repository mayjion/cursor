#!/usr/bin/env python3
"""将 T+1 验证样本扩大约 10 倍。

收集模式：凡涨停日且能算清次日最低价+10日最高价+10日主力/量比，一律入库；
再用离线 probe 按观察池/重点池条件算胜率（不在采集阶段硬过滤掉样本）。
"""
from __future__ import annotations

import argparse
import asyncio
import random
import sys
from dataclasses import asdict
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

import httpx

from scripts.validate_limitup_rules import (
    DEFAULT_RULES,
    HEADERS,
    SignalHit,
    append_run,
    fetch_flows,
    fetch_klines,
    fetch_large_cap_universe,
    load_runs,
    probe_filters,
    write_summary,
    _is_limit_up,
)

TARGET_UNIQUE = 1600


def collect_all_limitups(
    *,
    code: str,
    name: str,
    market_cap_yi: float,
    bars: list[dict[str, Any]],
    flows: dict[str, float],
    success_ret: float = 0.08,
    flow_window: int = 10,
    forward_days: int = 10,
) -> list[SignalHit]:
    """收集全部可评估涨停事件（不做放量/主力门槛过滤）。"""
    w = flow_window
    fwd = forward_days
    if len(bars) < w + fwd + 2:
        return []
    hits: list[SignalHit] = []
    for i in range(w, len(bars) - fwd):
        sig = bars[i]
        chg = float(sig.get("change_pct") or 0)
        if not _is_limit_up(chg, code):
            continue
        pre = bars[i - w : i]
        vols = [float(b.get("volume") or 0) for b in pre]
        if any(v <= 0 for v in vols):
            continue
        prev5, near5 = vols[:5], vols[5:]
        ma_prev = sum(prev5) / 5.0
        ma_near = sum(near5) / 5.0
        if ma_prev <= 0:
            continue
        vol_ratio = ma_near / ma_prev
        chain = prev5[-1:] + near5
        up_days = sum(1 for j in range(1, len(chain)) if chain[j] > chain[j - 1])

        flow_vals: list[float] = []
        ok_flow = True
        for b in pre:
            d = str(b.get("date") or b.get("trade_date") or "")
            if d not in flows:
                ok_flow = False
                break
            flow_vals.append(float(flows[d]))
        if not ok_flow:
            continue
        flow_sum = sum(flow_vals)
        flow_prev5 = sum(flow_vals[:5])
        flow_near5 = sum(flow_vals[5:])
        mcap_yuan = market_cap_yi * 1e8
        flow_to_mcap = (flow_sum / mcap_yuan) if mcap_yuan > 0 else 0.0

        buy = bars[i + 1]
        entry = float(buy.get("low") or 0)
        if entry <= 0:
            continue
        window = bars[i + 1 : i + 1 + fwd]
        if len(window) < fwd:
            continue
        max_high = max(float(b.get("high") or 0) for b in window)
        max_close = max(float(b.get("close") or 0) for b in window)
        d10_close = float(window[-1].get("close") or 0)
        if max_high <= 0:
            continue
        max_high_ret = max_high / entry - 1.0
        hits.append(
            SignalHit(
                code=str(code).zfill(6),
                name=name,
                signal_date=str(sig.get("date") or ""),
                buy_date=str(buy.get("date") or ""),
                market_cap_yi=float(market_cap_yi),
                flow_sum_10=round(flow_sum, 2),
                flow_near5=round(flow_near5, 2),
                flow_prev5=round(flow_prev5, 2),
                flow_to_mcap=round(flow_to_mcap, 6),
                vol_ma_ratio=round(vol_ratio, 3),
                up_days=up_days,
                signal_chg=round(chg, 2),
                entry_low=round(entry, 4),
                fwd_max_high_ret=round(max_high_ret, 4),
                fwd_max_close_ret=round(max_close / entry - 1.0, 4),
                fwd_d10_close_ret=round(d10_close / entry - 1.0, 4),
                success=max_high_ret >= success_ret,
                is_limit_up=True,
            )
        )
    return hits


def _unique(runs: list) -> list[dict]:
    seen: set[tuple] = set()
    out: list[dict] = []
    for r in runs:
        for h in r.get("hits") or []:
            k = (h.get("code"), h.get("signal_date"))
            if k in seen:
                continue
            seen.add(k)
            out.append(h)
    return out


async def _one(client, sem, s, lookback):
    code = s["code"]
    async with sem:
        try:
            bars = await fetch_klines(client, code, limit=lookback)
            await asyncio.sleep(0.06)
            flows = await fetch_flows(client, code, limit=min(lookback, 450))
            await asyncio.sleep(0.06)
            hits = collect_all_limitups(
                code=code,
                name=s["name"],
                market_cap_yi=float(s["market_cap_yi"]),
                bars=bars,
                flows=flows,
            )
            return code, hits, None
        except Exception as exc:  # noqa: BLE001
            return code, [], f"{type(exc).__name__}: {exc}"


async def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--min-yi", type=float, default=50.0)
    ap.add_argument("--lookback", type=int, default=500)
    ap.add_argument("--concurrency", type=int, default=6)
    ap.add_argument("--pages", type=int, default=25)
    ap.add_argument("--seed", type=int, default=2026081812)
    args = ap.parse_args()

    rng = random.Random(args.seed)
    async with httpx.AsyncClient(headers=HEADERS, timeout=40.0) as client:
        uni = await fetch_large_cap_universe(
            client, min_yi=args.min_yi, pages=args.pages, use_cache=False
        )
        sample = list(uni)
        rng.shuffle(sample)
        print(
            f"=== COLLECT-ALL seed={args.seed} n={len(sample)} "
            f"min_yi={args.min_yi} lookback={args.lookback} ===",
            flush=True,
        )
        sem = asyncio.Semaphore(args.concurrency)
        tasks = [_one(client, sem, s, args.lookback) for s in sample]
        all_hits: list = []
        fails = 0
        done = 0
        for coro in asyncio.as_completed(tasks):
            code, hits, err = await coro
            done += 1
            if err:
                fails += 1
                if fails <= 20 or done % 100 == 0:
                    print(f"[{done}/{len(sample)}] {code} FAIL {err}", flush=True)
            else:
                all_hits.extend(hits)
                if hits or done % 50 == 0:
                    print(
                        f"[{done}/{len(sample)}] {code} sig={len(hits)} "
                        f"cum={len(all_hits)} fails={fails}",
                        flush=True,
                    )

        total = len(all_hits)
        wins = sum(1 for h in all_hits if h.success)
        rules = dict(DEFAULT_RULES)
        rules.update(
            {
                "entry_mode": "t1_low",
                "collect_all_limitups": True,
                "min_market_cap_yi": args.min_yi,
                "lookback_bars": args.lookback,
                "success_ret": 0.08,
                "prefer_limit_up": True,
                "min_flow_to_mcap": 0.0,
                "min_vol_ma_ratio": 0.0,
                "require_flow_accelerate": False,
                "require_flow_sum_positive": False,
            }
        )
        payload = {
            "ts": datetime.now(timezone.utc)
            .astimezone()
            .isoformat(timespec="seconds"),
            "seed": args.seed,
            "n_stocks": len(sample),
            "rules": rules,
            "signal_count": total,
            "success_count": wins,
            "win_rate": None if not total else round(wins / total, 4),
            "limit_up_signal_count": total,
            "limit_up_success_count": wins,
            "limit_up_win_rate": None if not total else round(wins / total, 4),
            "avg_fwd_max_high_ret": (
                None
                if not all_hits
                else round(sum(h.fwd_max_high_ret for h in all_hits) / total, 4)
            ),
            "stocks": [],
            "hits": [asdict(h) for h in all_hits],
            "batch": True,
            "expand_10x": True,
            "collect_all": True,
            "fetch_fails": fails,
        }
        if total:
            append_run(payload)
        print(
            f"COLLECT DONE signals={total} wins={wins} wr={payload['win_rate']} fails={fails}",
            flush=True,
        )

    runs = load_runs()
    hits = _unique(runs)
    print(f"\n=== UNIQUE TOTAL: {len(hits)} (target ~{TARGET_UNIQUE}) ===", flush=True)

    def wr(pred, thr):
        sub = [h for h in hits if pred(h)]
        if not sub:
            return None
        w = sum(1 for h in sub if (h.get("fwd_max_high_ret") or 0) >= thr)
        return f"{w}/{len(sub)}={w/len(sub):.1%}"

    gt100 = lambda h: (h.get("market_cap_yi") or 0) >= 100
    print("---- 分池胜率（含扩样后）----")
    for thr in (0.08, 0.10, 0.12):
        print(f"\n目标≥{thr:.0%}")
        print("  全样本:", wr(lambda h: True, thr))
        print("  ≥100亿:", wr(gt100, thr))
        print(
            "  观察≥0.5% & ≥100亿:",
            wr(
                lambda h: gt100(h) and (h.get("flow_to_mcap") or 0) >= 0.005,
                thr,
            ),
        )
        print(
            "  重点≥0.8% & ≥100亿:",
            wr(
                lambda h: gt100(h) and (h.get("flow_to_mcap") or 0) >= 0.008,
                thr,
            ),
        )
        print(
            "  重点≥0.8%+放量1.2-1.8 & ≥100亿:",
            wr(
                lambda h: gt100(h)
                and (h.get("flow_to_mcap") or 0) >= 0.008
                and 1.2 <= (h.get("vol_ma_ratio") or 0) <= 1.8,
                thr,
            ),
        )

    print("\n" + write_summary(runs), flush=True)
    print(probe_filters(runs, min_n=100), flush=True)


if __name__ == "__main__":
    asyncio.run(main())
