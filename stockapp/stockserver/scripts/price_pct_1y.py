#!/usr/bin/env python3
"""把日K补到约一年以上，并回测「涨停前收盘处于近1年分位≤30%」。"""
from __future__ import annotations

import asyncio
import json
import statistics
import sys
from pathlib import Path
from typing import Any

import httpx

sys.path.insert(0, str(Path(__file__).resolve().parent))

from improve_avg_pnl import eval_exits  # noqa: E402
from joint_rule_search import apply_rule, fill_entry  # noqa: E402
from optimize_mid_price import BAR_DIR, FLOW_DIR, W, extract_features, load_universe  # noqa: E402
from validate_limitup_rules import BAR_CACHE_DIR, HEADERS, fetch_klines  # noqa: E402

OUT = Path(__file__).resolve().parents[1] / "data" / "rule_validation" / "price_pct_1y.json"
LOOKBACK = 250
MIN_BARS = 180
FOCUS = {
    "flow": 0.015,
    "vol_min": 1.2,
    "vol_max": 2.2,
    "up_days": 3,
    "no_pulse": True,
    "accel": True,
    "flow_pos": True,
}


def _closes(bars: list[dict[str, Any]]) -> list[float]:
    out: list[float] = []
    for b in bars:
        c = b.get("close")
        if c is None:
            continue
        try:
            v = float(c)
        except (TypeError, ValueError):
            continue
        if v > 0:
            out.append(v)
    return out


def hist_pos(bars: list[dict[str, Any]], i: int) -> dict[str, float] | None:
    """涨停日前一年（不含涨停日），用前一日收盘算分位和高低点位置。"""
    if i < 2:
        return None
    pre = bars[max(0, i - LOOKBACK) : i]
    closes = _closes(pre)
    if len(closes) < MIN_BARS:
        return None
    px = closes[-1]
    rank = sum(1 for c in closes if c <= px) / len(closes)
    lo, hi = min(closes), max(closes)
    rng = (px - lo) / (hi - lo) if hi > lo else 1.0
    return {
        "n": float(len(closes)),
        "rank": rank,
        "range_pos": rng,
        "px": px,
    }


def collect() -> list[dict[str, Any]]:
    universe = load_universe()
    raw: list[dict[str, Any]] = []
    for bar_path in sorted(BAR_DIR.glob("*.json")):
        code = bar_path.stem.zfill(6)
        flow_path = FLOW_DIR / f"{code}.json"
        if not flow_path.exists():
            continue
        bars = json.loads(bar_path.read_text(encoding="utf-8"))
        flows = {str(k): float(v) for k, v in json.loads(flow_path.read_text()).items()}
        meta = universe.get(code) or {}
        name = str(meta.get("name") or code)
        mcap = float(meta.get("market_cap_yi") or 0)
        if not isinstance(bars, list) or len(bars) < W + 12:
            continue
        for i in range(W, len(bars) - 10):
            feat = extract_features(
                code=code,
                name=name,
                market_cap_yi=mcap,
                bars=bars,
                i=i,
                flows=flows,
            )
            if not feat:
                continue
            zt = float(bars[i].get("close") or 0)
            t1 = bars[i + 1]
            if zt <= 0:
                continue
            pos = hist_pos(bars, i)
            if not pos:
                continue
            feat["zt_close"] = zt
            feat["t1_open"] = float(t1.get("open") or 0)
            feat["t1_low"] = float(t1.get("low") or 0)
            feat["px_rank"] = pos["rank"]
            feat["px_range"] = pos["range_pos"]
            feat["hist_n"] = int(pos["n"])
            raw.append(feat)
    uniq: dict[tuple[str, str], dict[str, Any]] = {}
    for r in raw:
        uniq[(r["code"], r["signal_date"])] = r
    return list(uniq.values())


async def extend_bars(*, limit: int = 520) -> dict[str, int]:
    files = sorted(BAR_CACHE_DIR.glob("*.json"))
    need = []
    for p in files:
        try:
            rows = json.loads(p.read_text(encoding="utf-8"))
        except Exception:  # noqa: BLE001
            rows = []
        if not isinstance(rows, list) or len(rows) < 480:
            need.append(p.stem.zfill(6))
    print(f"bar files={len(files)} need_extend={len(need)}")
    ok = fail = 0
    sem = asyncio.Semaphore(3)

    async with httpx.AsyncClient(headers=HEADERS, timeout=30.0) as client:

        async def one(code: str) -> None:
            nonlocal ok, fail
            cpath = BAR_CACHE_DIR / f"{code}.json"
            async with sem:
                try:
                    if cpath.exists():
                        cpath.unlink()
                    rows = await fetch_klines(client, code, limit=limit)
                    if len(rows) < 300:
                        fail += 1
                        print(f"  short {code} n={len(rows)}")
                    else:
                        ok += 1
                        if ok % 40 == 0:
                            print(f"  extended {ok}/{len(need)} fail={fail}")
                except Exception as exc:  # noqa: BLE001
                    fail += 1
                    print(f"  FAIL {code} {exc}")
                await asyncio.sleep(0.08)

        await asyncio.gather(*(one(c) for c in need))
    lens = []
    for p in BAR_CACHE_DIR.glob("*.json"):
        try:
            lens.append(len(json.loads(p.read_text(encoding="utf-8"))))
        except Exception:  # noqa: BLE001
            pass
    return {
        "need": len(need),
        "ok": ok,
        "fail": fail,
        "median_len": int(statistics.median(lens)) if lens else 0,
        "min_len": min(lens) if lens else 0,
        "max_len": max(lens) if lens else 0,
    }


def summarize(rows: list[dict[str, Any]]) -> dict[str, Any]:
    if not rows:
        return {"n": 0}
    ranks = [r["px_rank"] for r in rows]
    rngs = [r["px_range"] for r in rows]
    return {
        "n": len(rows),
        "median_rank": round(statistics.median(ranks), 3),
        "median_range": round(statistics.median(rngs), 3),
        "pct_rank_le_30": round(sum(1 for x in ranks if x <= 0.30) / len(ranks) * 100, 1),
        "pct_range_le_30": round(sum(1 for x in rngs if x <= 0.30) / len(rngs) * 100, 1),
    }


def main_eval() -> dict[str, Any]:
    base = collect()
    focus = apply_rule(base, FOCUS)
    buckets = [
        ("现行重点（有1年K）", focus),
        ("+收盘分位≤30%", [r for r in focus if r["px_rank"] <= 0.30]),
        ("+收盘分位≤40%", [r for r in focus if r["px_rank"] <= 0.40]),
        ("+高低点位置≤30%", [r for r in focus if r["px_range"] <= 0.30]),
        ("+高低点位置≤40%", [r for r in focus if r["px_range"] <= 0.40]),
        ("分位>70%（对照）", [r for r in focus if r["px_rank"] > 0.70]),
    ]
    rows_out = []
    for name, rs in buckets:
        st = eval_exits(rs, k=1.0, days=10, target=0.09)
        rec = {"name": name, "dist": summarize(rs)}
        if st:
            rec["bt"] = st
        else:
            rec["bt"] = {"signals": len(rs), "filled": 0, "note": "成交不足30"}
            # 仍给出小样本均值
            filled_rets = []
            for r in rs:
                entry = fill_entry(r, 1.0)
                if entry is None:
                    continue
                hit = any(h >= entry * 1.09 for h in r["highs"][:10])
                filled_rets.append(0.09 if hit else r["closes"][9] / entry - 1.0)
            if filled_rets:
                rec["bt"] = {
                    "signals": len(rs),
                    "filled": len(filled_rets),
                    "fill_pct": round(len(filled_rets) / len(rs) * 100, 1),
                    "hit_pct": round(sum(1 for x in filled_rets if abs(x - 0.09) < 1e-9) / len(filled_rets) * 100, 1),
                    "avg_realized": round(statistics.mean(filled_rets), 4),
                    "small_n": True,
                }
        rows_out.append(rec)
        bt = rec["bt"]
        print(
            f"{name:20} sig={len(rs):3} filled={bt.get('filled')} "
            f"avg={bt.get('avg_realized')} hit={bt.get('hit_pct')} dist={rec['dist']}"
        )
    return {
        "n_base_with_1y": len(base),
        "date_min": min((r["signal_date"] for r in base), default=None),
        "date_max": max((r["signal_date"] for r in base), default=None),
        "rows": rows_out,
    }


async def main() -> None:
    meta = await extend_bars()
    print("extend", meta)
    result = main_eval()
    payload = {"extend": meta, **result}
    OUT.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
    print("wrote", OUT)


if __name__ == "__main__":
    asyncio.run(main())
