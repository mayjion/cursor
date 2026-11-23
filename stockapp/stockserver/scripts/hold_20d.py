#!/usr/bin/env python3
"""同一批可看 20 日的信号上，对比 10/15/20 日持有。"""
from __future__ import annotations

import json
import statistics
import sys
from collections import Counter
from pathlib import Path
from typing import Any

import optimize_mid_price as omp

omp.MAX_FWD = 20

sys.path.insert(0, str(Path(__file__).resolve().parent))
from improve_avg_pnl import eval_exits  # noqa: E402
from joint_rule_search import apply_rule, fill_entry  # noqa: E402
from optimize_mid_price import BAR_DIR, FLOW_DIR, W, extract_features, load_universe  # noqa: E402

OUT = Path(__file__).resolve().parents[1] / "data" / "rule_validation" / "hold_20d.json"
FWD = 20
FOCUS = {
    "flow": 0.015,
    "vol_min": 1.2,
    "vol_max": 2.2,
    "up_days": 3,
    "no_pulse": True,
    "accel": True,
    "flow_pos": True,
}
OLD = {
    "flow": 0.010,
    "vol_min": 1.1,
    "vol_max": 0,
    "up_days": 3,
    "no_pulse": True,
    "accel": False,
    "flow_pos": True,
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
        if not isinstance(bars, list) or len(bars) < W + FWD + 2:
            continue
        for i in range(W, len(bars) - FWD):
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


def hit_day(row: dict[str, Any], target: float) -> int | None:
    entry = fill_entry(row, 1.0)
    if entry is None:
        return None
    for d, h in enumerate(row["highs"][:FWD], start=1):
        if h >= entry * (1 + target):
            return d
    return None


def main() -> None:
    base = collect()
    focus = apply_rule(base, FOCUS)
    old = apply_rule(base, OLD)
    payload: dict[str, Any] = {
        "n_base": len(base),
        "date_min": min((r["signal_date"] for r in base), default=None),
        "date_max": max((r["signal_date"] for r in base), default=None),
        "n_focus": len(focus),
        "n_old": len(old),
        "windows": {},
    }
    for name, rows in (("focus_v3", focus), ("old_1pct", old)):
        payload["windows"][name] = {}
        for tp in (0.07, 0.09, 0.10):
            payload["windows"][name][f"tp{int(tp*100)}"] = {
                str(d): eval_exits(rows, k=1.0, days=d, target=tp) for d in (10, 15, 20)
            }

    # 晚到止盈：10 日未触、20 日触
    late: dict[str, Any] = {}
    for tp in (0.07, 0.09):
        days10, days20, never = [], [], []
        filled = 0
        for r in focus:
            d = hit_day(r, tp)
            entry = fill_entry(r, 1.0)
            if entry is None:
                continue
            filled += 1
            if d is None:
                never.append(r["closes"][19] / entry - 1.0)
            elif d <= 10:
                days10.append(d)
            else:
                days20.append(d)
        late[f"tp{int(tp*100)}"] = {
            "filled": filled,
            "hit_by_10": len(days10),
            "hit_11_20": len(days20),
            "never_20": len(never),
            "late_days": dict(Counter(days20)),
            "avg_never20": round(statistics.mean(never), 4) if never else None,
            "med_never20": round(statistics.median(never), 4) if never else None,
        }
    payload["late"] = late

    # 10 日未触的人，第 10 日收盘 vs 第 20 日收盘
    miss_path = []
    for r in focus:
        entry = fill_entry(r, 1.0)
        if entry is None:
            continue
        d = hit_day(r, 0.09)
        if d is not None and d <= 10:
            continue
        r10 = r["closes"][9] / entry - 1.0
        r20 = r["closes"][19] / entry - 1.0
        hit_late = d is not None
        miss_path.append({"r10": round(r10, 4), "r20": round(r20, 4), "late_hit": hit_late})
    if miss_path:
        improved = sum(1 for x in miss_path if x["r20"] > x["r10"])
        payload["miss10_path"] = {
            "n": len(miss_path),
            "avg_r10": round(statistics.mean([x["r10"] for x in miss_path]), 4),
            "avg_r20": round(statistics.mean([x["r20"] for x in miss_path]), 4),
            "improved_n": improved,
            "late_hit_n": sum(1 for x in miss_path if x["late_hit"]),
        }

    OUT.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
    print(json.dumps(payload, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
