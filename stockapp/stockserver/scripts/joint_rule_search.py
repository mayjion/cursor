#!/usr/bin/env python3
"""联合搜索：选股过滤 × 限价k × 止盈 × 持有窗，目标是更高触及率且更高已实现涨幅。"""
from __future__ import annotations

import json
import statistics
import sys
from itertools import product
from pathlib import Path
from typing import Any

sys.path.insert(0, str(Path(__file__).resolve().parent))

from optimize_mid_price import (  # noqa: E402
    BAR_DIR,
    FLOW_DIR,
    MAX_FWD,
    W,
    apply_rule,
    extract_features,
    label_rule,
    load_universe,
)

OUT = Path(__file__).resolve().parents[1] / "data" / "rule_validation" / "joint_rule_search.json"
MIN_FILL = 20


def collect_base() -> list[dict[str, Any]]:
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
            zt = float(bars[i].get("close") or 0)
            t1 = bars[i + 1]
            if zt <= 0:
                continue
            feat["zt_close"] = zt
            feat["t1_open"] = float(t1.get("open") or 0)
            feat["t1_low"] = float(t1.get("low") or 0)
            raw.append(feat)
    uniq: dict[tuple[str, str], dict[str, Any]] = {}
    for r in raw:
        uniq[(r["code"], r["signal_date"])] = r
    return list(uniq.values())


def fill_entry(row: dict[str, Any], k: float) -> float | None:
    cap = row["zt_close"] * k
    opn, lo = row["t1_open"], row["t1_low"]
    if min(opn, lo, cap) <= 0:
        return None
    if lo > cap:
        return None
    return opn if opn <= cap else cap


def eval_combo(
    rows: list[dict[str, Any]],
    *,
    k: float,
    days: int,
    target: float,
) -> dict[str, Any] | None:
    filled: list[tuple[int | None, float]] = []
    for r in rows:
        entry = fill_entry(r, k)
        if entry is None:
            continue
        hit = None
        for d, h in enumerate(r["highs"][:days], start=1):
            if h >= entry * (1 + target):
                hit = d
                break
        last = r["closes"][days - 1]
        realized = target if hit is not None else last / entry - 1.0
        filled.append((hit, realized))
    nf = len(filled)
    if nf < MIN_FILL:
        return None
    rets = [x[1] for x in filled]
    hits = [x for x in filled if x[0] is not None]
    wins = [x for x in filled if x[1] > 0]
    return {
        "signals": len(rows),
        "filled": nf,
        "fill_pct": round(nf / len(rows) * 100, 1) if rows else 0,
        "hit_n": len(hits),
        "hit_pct": round(len(hits) / nf * 100, 1),
        "win_pct": round(len(wins) / nf * 100, 1),
        "avg_realized": round(statistics.mean(rets), 4),
        "median_realized": round(statistics.median(rets), 4),
        "avg_hold": round(statistics.mean([h[0] for h in hits]), 2) if hits else None,
        "exp_per_signal": round(sum(rets) / len(rows), 4) if rows else 0,
    }


def main() -> None:
    base = collect_base()
    baseline_rule = {
        "flow": 0.005,
        "vol_min": 1.1,
        "vol_max": 0,
        "up_days": 3,
        "no_pulse": True,
        "accel": False,
        "flow_pos": True,
    }
    base_rows = apply_rule(base, baseline_rule)
    baseline = eval_combo(base_rows, k=1.0, days=10, target=0.10)
    assert baseline is not None
    baseline["label"] = "当前：flow≥0.5% · vol≥1.1 · 天数≥3 · k=1.00 · 止盈10% · 10日"
    baseline["k"] = 1.0
    baseline["days"] = 10
    baseline["target"] = 0.10

    results: list[dict[str, Any]] = []
    flow_g = [0.005, 0.008, 0.01, 0.012]
    vol_g = [(1.1, 0), (1.2, 0), (1.3, 0), (1.2, 1.6), (1.2, 1.8)]
    up_g = [3, 4]
    accel_g = [False, True]
    k_g = [0.98, 1.00, 1.02]
    tp_g = [0.07, 0.08, 0.09, 0.10]
    day_g = [7, 10]

    for flow, (vmin, vmax), up, accel, k, tp, days in product(
        flow_g, vol_g, up_g, accel_g, k_g, tp_g, day_g
    ):
        rule = {
            "flow": flow,
            "vol_min": vmin,
            "vol_max": vmax,
            "up_days": up,
            "no_pulse": True,
            "accel": accel,
            "flow_pos": True,
        }
        rows = apply_rule(base, rule)
        if len(rows) < MIN_FILL:
            continue
        st = eval_combo(rows, k=k, days=days, target=tp)
        if not st:
            continue
        rec = {
            "label": label_rule(rule),
            "k": k,
            "target": tp,
            "days": days,
            **st,
        }
        rec["beat_hit"] = rec["hit_pct"] > baseline["hit_pct"] + 0.05
        rec["beat_avg"] = rec["avg_realized"] > baseline["avg_realized"] + 1e-6
        rec["beat_both"] = rec["beat_hit"] and rec["beat_avg"]
        rec["score"] = round(
            (rec["hit_pct"] - baseline["hit_pct"])
            + (rec["avg_realized"] - baseline["avg_realized"]) * 100
            + min(rec["filled"], 40) * 0.05,
            2,
        )
        results.append(rec)

    both = [r for r in results if r["beat_both"]]
    both.sort(key=lambda x: (-x["score"], -x["filled"]))
    # 稳健：成交≥30 且双赢
    robust = [r for r in both if r["filled"] >= 30]
    robust.sort(key=lambda x: (-x["avg_realized"], -x["hit_pct"], -x["filled"]))
    # 高胜率优先
    high_hit = sorted(both, key=lambda x: (-x["hit_pct"], -x["avg_realized"], -x["filled"]))
    # 高涨幅优先
    high_avg = sorted(both, key=lambda x: (-x["avg_realized"], -x["hit_pct"], -x["filled"]))

    payload = {
        "n_base_limitup": len(base),
        "baseline": baseline,
        "searched": len(results),
        "beat_both_n": len(both),
        "recommend_robust": robust[:8],
        "top_hit": high_hit[:8],
        "top_avg": high_avg[:8],
        "top_score": both[:12],
    }
    OUT.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
    print("base", len(base), "searched", len(results), "beat_both", len(both), "robust>=30", len(robust))
    print("baseline", baseline)
    print("--- robust ---")
    for r in robust[:8]:
        print(
            f"hit={r['hit_pct']}% avg={r['avg_realized']} n={r['filled']}/{r['signals']} "
            f"k={r['k']} tp={r['target']:.0%} {r['days']}d  {r['label']}"
        )
    print("--- top hit ---")
    for r in high_hit[:5]:
        print(
            f"hit={r['hit_pct']}% avg={r['avg_realized']} n={r['filled']} "
            f"k={r['k']} tp={r['target']:.0%} {r['days']}d  {r['label']}"
        )
    print("wrote", OUT)


if __name__ == "__main__":
    main()
