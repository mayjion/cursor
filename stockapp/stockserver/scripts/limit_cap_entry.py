#!/usr/bin/env python3
"""涨停价 × 固定比例 作为次日限价；高于该价放弃。"""
from __future__ import annotations

import json
import statistics
import sys
from pathlib import Path
from typing import Any

sys.path.insert(0, str(Path(__file__).resolve().parent))

from optimize_mid_price import (  # noqa: E402
    BAR_DIR,
    FLOW_DIR,
    MAX_FWD,
    TARGET,
    W,
    apply_rule,
    extract_features,
    load_universe,
)

OUT = Path(__file__).resolve().parents[1] / "data" / "rule_validation" / "limit_cap_entry.json"
KS = [0.95, 0.97, 0.98, 1.00, 1.02, 1.03, 1.05, 1.08, 1.10]
WINDOWS = [3, 5, 10]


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
        if not isinstance(bars, list) or len(bars) < W + MAX_FWD + 2:
            continue
        for i in range(W, len(bars) - MAX_FWD):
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
            sig = bars[i]
            t1 = bars[i + 1]
            zt = float(sig.get("close") or 0)
            if zt <= 0:
                continue
            feat["zt_close"] = zt
            feat["t1_open"] = float(t1.get("open") or 0)
            feat["t1_high"] = float(t1.get("high") or 0)
            feat["t1_low"] = float(t1.get("low") or 0)
            feat["t1_close"] = float(t1.get("close") or 0)
            raw.append(feat)
    uniq: dict[tuple[str, str], dict[str, Any]] = {}
    for r in raw:
        uniq[(r["code"], r["signal_date"])] = r
    current = {
        "flow": 0.005,
        "vol_min": 1.1,
        "vol_max": 0,
        "up_days": 3,
        "no_pulse": True,
        "accel": False,
        "flow_pos": True,
    }
    return apply_rule(list(uniq.values()), current)


def try_fill(row: dict[str, Any], k: float, mode: str) -> float | None:
    cap = row["zt_close"] * k
    opn, lo = row["t1_open"], row["t1_low"]
    if min(opn, lo, cap) <= 0:
        return None
    if mode == "limit":
        # 全天限价：最低价碰不到买价则放弃；碰到则成交在买价（开盘更低则按开盘）
        if lo > cap:
            return None
        return opn if opn <= cap else cap
    # 开盘过滤：开盘高于买价直接放弃，不高则按开盘买
    if opn > cap:
        return None
    return opn


def simulate(rows: list[dict[str, Any]], k: float, mode: str, days: int) -> dict[str, Any]:
    filled: list[dict[str, Any]] = []
    skipped = 0
    for r in rows:
        entry = try_fill(r, k, mode)
        if entry is None:
            skipped += 1
            continue
        highs = r["highs"][:days]
        closes = r["closes"][:days]
        hit = None
        for d, h in enumerate(highs, start=1):
            if h >= entry * (1 + TARGET):
                hit = d
                break
        last = closes[-1]
        dret = last / entry - 1.0
        realized = TARGET if hit is not None else dret
        filled.append(
            {
                "entry": entry,
                "hit": hit,
                "realized": realized,
                "vs_zt": entry / r["zt_close"] - 1.0,
            }
        )
    n = len(rows)
    nf = len(filled)
    if nf == 0:
        return {
            "k": k,
            "mode": mode,
            "days": days,
            "signals": n,
            "filled": 0,
            "skipped": skipped,
            "fill_pct": 0.0,
        }
    rets = [x["realized"] for x in filled]
    hits = [x for x in filled if x["hit"] is not None]
    wins = [x for x in rets if x > 0]
    timed = [x["realized"] for x in filled if x["hit"] is None]
    return {
        "k": k,
        "k_pct": round(k * 100, 1),
        "mode": mode,
        "days": days,
        "signals": n,
        "filled": nf,
        "skipped": skipped,
        "fill_pct": round(nf / n * 100, 1),
        "hit_n": len(hits),
        "hit_pct": round(len(hits) / nf * 100, 1),
        "hit_pct_all": round(len(hits) / n * 100, 1),
        "win_pct": round(len(wins) / nf * 100, 1),
        "avg_realized": round(statistics.mean(rets), 4),
        "median_realized": round(statistics.median(rets), 4),
        "avg_hold_hit": round(statistics.mean([x["hit"] for x in hits]), 2) if hits else None,
        "avg_entry_vs_zt": round(statistics.mean([x["vs_zt"] for x in filled]), 4),
        "avg_timed": round(statistics.mean(timed), 4) if timed else None,
        "expectancy_per_signal": round(sum(rets) / n, 4),
    }


def main() -> None:
    rows = collect()
    grid: list[dict[str, Any]] = []
    for mode in ("limit", "open_skip"):
        for k in KS:
            for d in WINDOWS:
                grid.append(simulate(rows, k, mode, d))

    def pick(mode: str, days: int) -> list[dict[str, Any]]:
        return [g for g in grid if g["mode"] == mode and g["days"] == days]

    payload = {
        "n_signals": len(rows),
        "note": "买价=涨停收盘价×k。limit=全天限价（最低价碰不到则放弃）；open_skip=开盘高于买价直接放弃、否则开盘买。止盈=买入后N日内最高价触及+10%，否则末日收盘了结。",
        "date_min": min(r["signal_date"] for r in rows),
        "date_max": max(r["signal_date"] for r in rows),
        "limit_10": pick("limit", 10),
        "limit_5": pick("limit", 5),
        "limit_3": pick("limit", 3),
        "open_10": pick("open_skip", 10),
        "open_5": pick("open_skip", 5),
        "best": sorted(
            [g for g in grid if g.get("filled", 0) >= 20],
            key=lambda x: (-x["avg_realized"], -x["fill_pct"]),
        )[:8],
    }
    OUT.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
    print("signals", len(rows))
    for g in pick("limit", 10):
        print(
            f"limit k={g['k']:.2f} fill={g['fill_pct']:5}% hit={g.get('hit_pct')}% "
            f"wr={g.get('win_pct')}% avg={g.get('avg_realized')} exp/sig={g.get('expectancy_per_signal')} n={g['filled']}"
        )
    print("--- open_skip 10d ---")
    for g in pick("open_skip", 10):
        print(
            f"open  k={g['k']:.2f} fill={g['fill_pct']:5}% hit={g.get('hit_pct')}% "
            f"wr={g.get('win_pct')}% avg={g.get('avg_realized')} n={g['filled']}"
        )
    print("wrote", OUT)


if __name__ == "__main__":
    main()
