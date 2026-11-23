#!/usr/bin/env python3
"""在扩大样本上搜：过滤 + 止损/时间止损，目标抬高平均实现。"""
from __future__ import annotations

import json
import statistics
import sys
from itertools import product
from pathlib import Path
from typing import Any

sys.path.insert(0, str(Path(__file__).resolve().parent))

from joint_rule_search import apply_rule, collect_base, fill_entry  # noqa: E402

OUT = Path(__file__).resolve().parents[1] / "data" / "rule_validation" / "improve_avg_pnl.json"
MIN_FILL = 30
FOCUS = {
    "flow": 0.010,
    "vol_min": 1.1,
    "vol_max": 0,
    "up_days": 3,
    "no_pulse": True,
    "accel": False,
    "flow_pos": True,
}


def eval_exits(
    rows: list[dict[str, Any]],
    *,
    k: float,
    days: int,
    target: float,
    sl: float = 0.0,
    time_stop: int = 0,
    sl_first: bool = True,
) -> dict[str, Any] | None:
    filled: list[tuple[str, int, float]] = []
    for r in rows:
        entry = fill_entry(r, k)
        if entry is None:
            continue
        highs = r["highs"][:days]
        lows = r.get("lows") or [0.0] * days
        closes = r["closes"][:days]
        if len(highs) < days or len(lows) < days:
            continue
        reason, hold, realized = "eod", days, closes[-1] / entry - 1.0
        for d in range(days):
            hit_tp = highs[d] >= entry * (1 + target)
            hit_sl = sl > 0 and lows[d] <= entry * (1 - sl)
            if hit_tp and hit_sl:
                if sl_first:
                    reason, hold, realized = "sl", d + 1, -sl
                else:
                    reason, hold, realized = "tp", d + 1, target
                break
            if sl_first:
                if hit_sl:
                    reason, hold, realized = "sl", d + 1, -sl
                    break
                if hit_tp:
                    reason, hold, realized = "tp", d + 1, target
                    break
            else:
                if hit_tp:
                    reason, hold, realized = "tp", d + 1, target
                    break
                if hit_sl:
                    reason, hold, realized = "sl", d + 1, -sl
                    break
            if time_stop and (d + 1) >= time_stop:
                reason, hold, realized = "time", d + 1, closes[d] / entry - 1.0
                break
        filled.append((reason, hold, realized))
    nf = len(filled)
    if nf < MIN_FILL:
        return None
    rets = [x[2] for x in filled]
    wins = [x for x in rets if x > 0]
    misses = [x for x in rets if x <= 0]
    by = {k0: 0 for k0 in ("tp", "sl", "time", "eod")}
    for reason, _, _ in filled:
        by[reason] = by.get(reason, 0) + 1
    return {
        "signals": len(rows),
        "filled": nf,
        "fill_pct": round(nf / len(rows) * 100, 1) if rows else 0,
        "hit_pct": round(by["tp"] / nf * 100, 1),
        "win_pct": round(len(wins) / nf * 100, 1),
        "avg_realized": round(statistics.mean(rets), 4),
        "median_realized": round(statistics.median(rets), 4),
        "avg_win": round(statistics.mean(wins), 4) if wins else None,
        "avg_lose": round(statistics.mean(misses), 4) if misses else None,
        "avg_hold": round(statistics.mean([x[1] for x in filled]), 2),
        "exp_per_signal": round(sum(rets) / len(rows), 4) if rows else 0,
        "exit": by,
        "sl_first": sl_first,
    }


def filt(rows: list[dict[str, Any]], spec: dict[str, Any]) -> list[dict[str, Any]]:
    out = []
    for r in rows:
        if spec.get("first_board") and int(r.get("consec") or 1) != 1:
            continue
        if spec.get("max_consec") is not None and int(r.get("consec") or 1) > int(spec["max_consec"]):
            continue
        if spec.get("board") and r.get("board") != spec["board"]:
            continue
        if spec.get("no_cyb_kcb") and r.get("board") in ("cyb", "kcb"):
            continue
        if spec.get("min_mcap") and r["market_cap_yi"] < float(spec["min_mcap"]):
            continue
        if spec.get("max_mcap") and r["market_cap_yi"] > float(spec["max_mcap"]):
            continue
        if spec.get("max_gap") is not None and r.get("t1_gap", 0) > float(spec["max_gap"]):
            continue
        if spec.get("min_gap") is not None and r.get("t1_gap", 0) < float(spec["min_gap"]):
            continue
        if spec.get("max_pre_ret") is not None and r.get("pre_ret_5", 0) > float(spec["max_pre_ret"]):
            continue
        if spec.get("max_zt_vol") is not None and r.get("zt_vol_ratio", 0) > float(spec["max_zt_vol"]):
            continue
        if spec.get("accel") and not r.get("flow_accel"):
            continue
        out.append(r)
    return out


def pack(name: str, spec: dict[str, Any], st: dict[str, Any], extra: dict[str, Any]) -> dict[str, Any]:
    return {"name": name, "filter": spec, **extra, **st}


def main() -> None:
    base = collect_base()
    focus = apply_rule(base, FOCUS)
    baseline = eval_exits(focus, k=1.0, days=10, target=0.09)
    assert baseline is not None
    print("baseline", baseline)

    probes: list[dict[str, Any]] = []

    # 1) 单变量：止损 / 时间止损 / 止盈（保守：同日先止损）
    for sl in (0.0, 0.04, 0.05, 0.06, 0.07, 0.08, 0.10):
        for tp in (0.07, 0.08, 0.09, 0.10, 0.12):
            for days in (5, 7, 10):
                for ts in (0, 3, 5):
                    if ts and ts >= days:
                        continue
                    st = eval_exits(focus, k=1.0, days=days, target=tp, sl=sl, time_stop=ts)
                    if not st:
                        continue
                    probes.append(
                        pack(
                            "exit_only",
                            {},
                            st,
                            {"k": 1.0, "tp": tp, "days": days, "sl": sl, "time_stop": ts},
                        )
                    )

    # 乐观同日先止盈，对照止损是否被同日歧义夸大
    for sl in (0.05, 0.06, 0.08):
        st = eval_exits(focus, k=1.0, days=10, target=0.09, sl=sl, sl_first=False)
        if st:
            probes.append(
                pack(
                    "exit_opt",
                    {},
                    st,
                    {"k": 1.0, "tp": 0.09, "days": 10, "sl": sl, "time_stop": 0},
                )
            )

    # 2) 单变量过滤（现行 9%/10日，无止损）
    filter_specs = [
        ("首板", {"first_board": True}),
        ("最多2板", {"max_consec": 2}),
        ("只要主板", {"board": "main"}),
        ("只要创业板", {"board": "cyb"}),
        ("只要科创板", {"board": "kcb"}),
        ("剔除双创", {"no_cyb_kcb": True}),
        ("市值≥200亿", {"min_mcap": 200}),
        ("市值≥300亿", {"min_mcap": 300}),
        ("市值≥500亿", {"min_mcap": 500}),
        ("市值100-300亿", {"min_mcap": 100, "max_mcap": 300}),
        ("市值300-800亿", {"min_mcap": 300, "max_mcap": 800}),
        ("次日低开≤2%", {"max_gap": -0.0, "min_gap": -0.02}),
        ("次日不低开", {"min_gap": 0.0}),
        ("次日低开>2%", {"max_gap": -0.02}),
        ("涨停前5日涨幅≤8%", {"max_pre_ret": 0.08}),
        ("涨停前5日涨幅≤15%", {"max_pre_ret": 0.15}),
        ("涨停量/近5均量≤2.5", {"max_zt_vol": 2.5}),
        ("近5资金≥前5", {"accel": True}),
    ]
    for name, spec in filter_specs:
        rows = filt(focus, spec)
        st = eval_exits(rows, k=1.0, days=10, target=0.09)
        if st:
            probes.append(pack(name, spec, st, {"k": 1.0, "tp": 0.09, "days": 10, "sl": 0, "time_stop": 0}))

    # 3) 选股门槛网格（含更严资金流/放量）
    for flow, vmin, vmax, up, accel in product(
        [0.008, 0.010, 0.012, 0.015, 0.020],
        [1.1, 1.2, 1.3],
        [0, 1.8, 2.2],
        [3, 4],
        [False, True],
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
        st = eval_exits(rows, k=1.0, days=10, target=0.09)
        if not st:
            continue
        probes.append(
            pack(
                f"flow≥{flow*100:.1f}% vol≥{vmin}"
                + (f"-{vmax}" if vmax else "")
                + (f" 天数≥{up}" if up != 3 else "")
                + (" 加速" if accel else ""),
                rule,
                st,
                {"k": 1.0, "tp": 0.09, "days": 10, "sl": 0, "time_stop": 0},
            )
        )

    # 4) 组合：有效过滤 × 止损 × 止盈（控制组合数）
    combo_filters = [
        ("现行重点", {}),
        ("首板", {"first_board": True}),
        ("主板", {"no_cyb_kcb": True}),
        ("首板+主板", {"first_board": True, "no_cyb_kcb": True}),
        ("市值≥200", {"min_mcap": 200}),
        ("首板+市值≥200", {"first_board": True, "min_mcap": 200}),
        ("前5日涨幅≤15%", {"max_pre_ret": 0.15}),
        ("首板+前5≤15%", {"first_board": True, "max_pre_ret": 0.15}),
    ]
    for fname, spec in combo_filters:
        rows = filt(focus, spec)
        for sl, tp, days, ts in product((0.0, 0.05, 0.06, 0.08), (0.07, 0.09), (7, 10), (0, 5)):
            if ts and ts >= days:
                continue
            st = eval_exits(rows, k=1.0, days=days, target=tp, sl=sl, time_stop=ts)
            if not st:
                continue
            probes.append(
                pack(
                    fname,
                    spec,
                    st,
                    {"k": 1.0, "tp": tp, "days": days, "sl": sl, "time_stop": ts},
                )
            )

    def lift(p: dict[str, Any]) -> float:
        return p["avg_realized"] - baseline["avg_realized"]

    # 稳健：成交≥40，平均实现明显高于现行
    robust = [
        p
        for p in probes
        if p["filled"] >= 40
        and p.get("sl_first", True)
        and p["avg_realized"] >= baseline["avg_realized"] + 0.01
    ]
    robust.sort(key=lambda p: (-p["avg_realized"], -p["filled"], -p["hit_pct"]))

    # 成交≥30 的最高均实现
    top_avg = [p for p in probes if p.get("sl_first", True) and p["filled"] >= 30]
    top_avg.sort(key=lambda p: (-p["avg_realized"], -p["filled"]))

    # 单变量过滤对照
    uni = [p for p in probes if p["name"] not in ("exit_only", "exit_opt") and p["sl"] == 0 and p["tp"] == 0.09 and p["days"] == 10 and p["time_stop"] == 0]
    uni.sort(key=lambda p: (-p["avg_realized"], -p["filled"]))

    exit_only = [
        p
        for p in probes
        if p["name"] == "exit_only" and p["filled"] >= 40
    ]
    exit_only.sort(key=lambda p: (-p["avg_realized"], -p["filled"]))

    opt = [p for p in probes if p["name"] == "exit_opt"]

    payload = {
        "n_base": len(base),
        "n_focus": len(focus),
        "date_min": min((r["signal_date"] for r in focus), default=None),
        "date_max": max((r["signal_date"] for r in focus), default=None),
        "baseline": {"name": "现行重点 9%/10日/无止损", **baseline, "k": 1.0, "tp": 0.09, "days": 10, "sl": 0, "time_stop": 0},
        "searched": len(probes),
        "robust_n": len(robust),
        "robust": robust[:12],
        "top_avg": top_avg[:12],
        "exit_only_top": exit_only[:10],
        "exit_optimistic": opt,
        "uni_filters": uni[:15],
    }
    OUT.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
    print("searched", len(probes), "robust+1pct", len(robust))
    print("--- robust ---")
    for p in robust[:8]:
        print(
            f"avg={p['avg_realized']:+.2%} hit={p['hit_pct']}% n={p['filled']}/{p['signals']} "
            f"sl={p['sl']:.0%} tp={p['tp']:.0%} {p['days']}d ts={p['time_stop']}  {p['name']}"
        )
    print("--- top avg ---")
    for p in top_avg[:8]:
        print(
            f"avg={p['avg_realized']:+.2%} hit={p['hit_pct']}% n={p['filled']}/{p['signals']} "
            f"sl={p['sl']:.0%} tp={p['tp']:.0%} {p['days']}d ts={p['time_stop']}  {p['name']}"
        )
    print("--- uni ---")
    for p in uni[:8]:
        print(f"avg={p['avg_realized']:+.2%} hit={p['hit_pct']}% n={p['filled']}/{p['signals']}  {p['name']}")
    print("wrote", OUT)


if __name__ == "__main__":
    main()
