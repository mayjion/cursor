#!/usr/bin/env python3
"""用当前观察池规则，在已缓存日K/资金流上全量回测。

入场：涨停次日最低价。
出场：10 日内最高价触及目标则按目标止盈；否则第 10 日收盘止盈止损。
"""
from __future__ import annotations

import json
import statistics
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
OUT_DIR = ROOT / "data" / "rule_validation"
BAR_DIR = OUT_DIR / "cache_bars"
FLOW_DIR = OUT_DIR / "cache_flows"
UNIVERSE = OUT_DIR / "universe_cache.json"
OUT_JSON = OUT_DIR / "watch_pool_backtest.json"

# 与 config/limitup_board.yaml 对齐
CFG = {
    "min_market_cap_yi": 100.0,
    "flow_window": 10,
    "forward_days": 10,
    "min_vol_ma_ratio": 1.1,
    "max_vol_ma_ratio": 0.0,
    "min_up_days_in_5": 3,
    "reject_pulse_fake": True,
    "pulse_spike": 3.0,
    "require_flow_sum_positive": True,
    "watch_flow_to_mcap": 0.005,
    "focus_flow_to_mcap": 0.008,
    "target_ret": 0.10,
    "floor_ret": 0.08,
}


def _f(v: Any) -> float | None:
    if v is None or v == "" or v == "-":
        return None
    try:
        return float(v)
    except (TypeError, ValueError):
        return None


def is_limit_up(chg: float, code: str) -> bool:
    c = str(code).zfill(6)
    if c.startswith(("300", "301", "688", "689")):
        return chg >= 19.5
    return chg >= 9.7


def load_universe() -> dict[str, dict[str, Any]]:
    raw = json.loads(UNIVERSE.read_text(encoding="utf-8"))
    out: dict[str, dict[str, Any]] = {}
    for row in raw.get("rows") or []:
        code = str(row.get("code") or "").zfill(6)
        out[code] = row
    return out


def passes_hard_filters(
    *,
    code: str,
    name: str,
    market_cap_yi: float,
    bars: list[dict[str, Any]],
    i: int,
    flows: dict[str, float],
) -> dict[str, Any] | None:
    w = int(CFG["flow_window"])
    if "ST" in (name or "").upper():
        return None
    if code.startswith(("4", "8")):  # 北交所
        return None
    if market_cap_yi < CFG["min_market_cap_yi"]:
        return None
    sig = bars[i]
    chg = float(sig.get("change_pct") or 0)
    if not is_limit_up(chg, code):
        return None
    pre = bars[i - w : i]
    if len(pre) < w:
        return None
    vols = [float(b.get("volume") or 0) for b in pre]
    if any(v <= 0 for v in vols):
        return None
    prev5, near5 = vols[:5], vols[5:]
    ma_prev = sum(prev5) / 5
    ma_near = sum(near5) / 5
    if ma_prev <= 0:
        return None
    vol_ratio = ma_near / ma_prev
    if vol_ratio < CFG["min_vol_ma_ratio"]:
        return None
    chain = prev5[-1:] + near5
    up_days = sum(1 for j in range(1, len(chain)) if chain[j] > chain[j - 1])
    if up_days < CFG["min_up_days_in_5"]:
        return None
    if CFG["reject_pulse_fake"]:
        spike = CFG["pulse_spike"]
        for j, v in enumerate(vols):
            if v > spike * ma_prev:
                after = vols[j + 1 : j + 3]
                if after and (sum(after) / len(after)) < 1.1 * ma_prev:
                    return None
    flow_vals: list[float] = []
    for b in pre:
        d = str(b.get("date") or "")
        if d not in flows:
            return None
        flow_vals.append(float(flows[d]))
    flow_sum = sum(flow_vals)
    if CFG["require_flow_sum_positive"] and flow_sum <= 0:
        return None
    mcap_yuan = market_cap_yi * 1e8
    flow_to_mcap = flow_sum / mcap_yuan if mcap_yuan > 0 else 0.0
    if flow_to_mcap < CFG["watch_flow_to_mcap"]:
        return None
    pool = "focus" if flow_to_mcap >= CFG["focus_flow_to_mcap"] else "watch"
    return {
        "chg": chg,
        "vol_ratio": vol_ratio,
        "up_days": up_days,
        "flow_sum": flow_sum,
        "flow_near5": sum(flow_vals[5:]),
        "flow_prev5": sum(flow_vals[:5]),
        "flow_to_mcap": flow_to_mcap,
        "pool": pool,
    }


def simulate_exit(window: list[dict[str, Any]], entry: float, target: float) -> dict[str, Any]:
    """触及目标按目标价止盈；否则第 10 日收盘平仓。"""
    max_high = 0.0
    hit_day: int | None = None
    for d, bar in enumerate(window, start=1):
        high = float(bar.get("high") or 0)
        max_high = max(max_high, high)
        if hit_day is None and high >= entry * (1 + target):
            hit_day = d
    d10_close = float(window[-1].get("close") or 0)
    max_high_ret = max_high / entry - 1.0 if entry > 0 else 0.0
    d10_ret = d10_close / entry - 1.0 if entry > 0 else 0.0
    if hit_day is not None:
        realized = target
        exit_reason = "target"
        hold_days = hit_day
    else:
        realized = d10_ret
        exit_reason = "d10_close"
        hold_days = len(window)
    return {
        "max_high_ret": round(max_high_ret, 4),
        "d10_close_ret": round(d10_ret, 4),
        "realized_ret": round(realized, 4),
        "exit_reason": exit_reason,
        "hold_days": hold_days,
        "hit_target": hit_day is not None,
        "hit_floor": max_high_ret >= CFG["floor_ret"],
    }


def pct(n: int, d: int) -> float:
    return 0.0 if d == 0 else round(n / d * 100, 1)


def mean(xs: list[float]) -> float:
    return round(statistics.mean(xs), 4) if xs else 0.0


def median(xs: list[float]) -> float:
    return round(statistics.median(xs), 4) if xs else 0.0


def summarize(trades: list[dict[str, Any]]) -> dict[str, Any]:
    n = len(trades)
    if n == 0:
        return {"n": 0}
    rets = [t["realized_ret"] for t in trades]
    highs = [t["max_high_ret"] for t in trades]
    d10s = [t["d10_close_ret"] for t in trades]
    hits = [t for t in trades if t["hit_target"]]
    floors = [t for t in trades if t["hit_floor"]]
    timed = [t for t in trades if t["exit_reason"] == "d10_close"]
    timed_rets = [t["realized_ret"] for t in timed]
    win_realized = [r for r in rets if r > 0]
    lose_realized = [r for r in rets if r < 0]
    flat = [r for r in rets if r == 0]
    # 未达标平仓里：盈利/亏损
    timed_win = [t for t in timed if t["realized_ret"] > 0]
    timed_lose = [t for t in timed if t["realized_ret"] < 0]
    hold = [t["hold_days"] for t in trades]
    # 收益分布桶
    buckets = {
        "亏超10%": 0,
        "亏0~10%": 0,
        "平": 0,
        "赚0~10%": 0,
        "赚正好10%": 0,
        "赚超10%": 0,
    }
    for r, t in zip(rets, trades):
        if t["exit_reason"] == "target":
            buckets["赚正好10%"] += 1
        elif r < -0.10:
            buckets["亏超10%"] += 1
        elif r < 0:
            buckets["亏0~10%"] += 1
        elif r == 0:
            buckets["平"] += 1
        elif r < 0.10:
            buckets["赚0~10%"] += 1
        else:
            buckets["赚超10%"] += 1
    return {
        "n": n,
        "hit_10_n": len(hits),
        "hit_10_pct": pct(len(hits), n),
        "hit_8_n": len(floors),
        "hit_8_pct": pct(len(floors), n),
        "timed_n": len(timed),
        "timed_pct": pct(len(timed), n),
        "realized_win_n": len(win_realized),
        "realized_win_pct": pct(len(win_realized), n),
        "realized_lose_n": len(lose_realized),
        "flat_n": len(flat),
        "avg_realized": mean(rets),
        "median_realized": median(rets),
        "avg_max_high": mean(highs),
        "avg_d10_close": mean(d10s),
        "avg_hold_days": round(sum(hold) / n, 2),
        "avg_win": mean(win_realized),
        "avg_lose": mean(lose_realized),
        "avg_timed": mean(timed_rets),
        "timed_win_n": len(timed_win),
        "timed_lose_n": len(timed_lose),
        "avg_timed_win": mean([t["realized_ret"] for t in timed_win]),
        "avg_timed_lose": mean([t["realized_ret"] for t in timed_lose]),
        "expectancy": mean(rets),
        "buckets": buckets,
        "date_min": min(t["signal_date"] for t in trades),
        "date_max": max(t["signal_date"] for t in trades),
        "stocks": len({t["code"] for t in trades}),
    }


def main() -> None:
    universe = load_universe()
    trades: list[dict[str, Any]] = []
    scanned = 0
    skipped_no_flow = 0
    w = int(CFG["flow_window"])
    fwd = int(CFG["forward_days"])

    for bar_path in sorted(BAR_DIR.glob("*.json")):
        code = bar_path.stem.zfill(6)
        flow_path = FLOW_DIR / f"{code}.json"
        if not flow_path.exists():
            skipped_no_flow += 1
            continue
        bars = json.loads(bar_path.read_text(encoding="utf-8"))
        flows_raw = json.loads(flow_path.read_text(encoding="utf-8"))
        if not isinstance(bars, list) or len(bars) < w + fwd + 2:
            continue
        flows = {str(k): float(v) for k, v in flows_raw.items()}
        meta = universe.get(code) or {}
        name = str(meta.get("name") or code)
        mcap = float(meta.get("market_cap_yi") or 0)
        scanned += 1
        for i in range(w, len(bars) - fwd):
            info = passes_hard_filters(
                code=code,
                name=name,
                market_cap_yi=mcap,
                bars=bars,
                i=i,
                flows=flows,
            )
            if not info:
                continue
            buy = bars[i + 1]
            entry = float(buy.get("low") or 0)
            if entry <= 0:
                continue
            window = bars[i + 1 : i + 1 + fwd]
            if len(window) < fwd:
                continue
            sim = simulate_exit(window, entry, CFG["target_ret"])
            trades.append(
                {
                    "code": code,
                    "name": name,
                    "pool": info["pool"],
                    "signal_date": str(bars[i].get("date") or ""),
                    "buy_date": str(buy.get("date") or ""),
                    "market_cap_yi": round(mcap, 2),
                    "signal_chg": round(info["chg"], 2),
                    "flow_to_mcap": round(info["flow_to_mcap"], 6),
                    "vol_ma_ratio": round(info["vol_ratio"], 3),
                    "entry": round(entry, 4),
                    **sim,
                }
            )

    # 去重：同一股票同一信号日
    uniq: dict[tuple[str, str], dict[str, Any]] = {}
    for t in trades:
        uniq[(t["code"], t["signal_date"])] = t
    trades = list(uniq.values())
    trades.sort(key=lambda t: (t["signal_date"], t["code"]))

    watch = [t for t in trades if t["pool"] == "watch"]
    focus = [t for t in trades if t["pool"] == "focus"]
    all_pool = trades  # 观察池口径=watch+focus（≥0.5%）

    def top_rows(rows: list[dict[str, Any]], key: str, n: int, reverse: bool) -> list[dict[str, Any]]:
        return sorted(rows, key=lambda t: t[key], reverse=reverse)[:n]

    payload = {
        "cfg": CFG,
        "universe_cached": scanned,
        "skipped_no_flow": skipped_no_flow,
        "all": summarize(all_pool),
        "watch_only": summarize(watch),
        "focus": summarize(focus),
        "best": top_rows(all_pool, "realized_ret", 12, True),
        "worst": top_rows(all_pool, "realized_ret", 12, False),
        "recent": sorted(all_pool, key=lambda t: t["signal_date"], reverse=True)[:20],
        "monthly": {},
    }

    monthly: dict[str, list[dict[str, Any]]] = {}
    for t in all_pool:
        ym = (t["signal_date"] or "")[:7]
        if not ym:
            continue
        monthly.setdefault(ym, []).append(t)
    payload["monthly"] = {
        ym: {
            "n": len(rows),
            "hit_10_pct": summarize(rows).get("hit_10_pct"),
            "avg_realized": summarize(rows).get("avg_realized"),
            "realized_win_pct": summarize(rows).get("realized_win_pct"),
        }
        for ym, rows in sorted(monthly.items())
        if len(rows) >= 1
    }

    OUT_JSON.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
    a = payload["all"]
    print(
        f"stocks={scanned} trades={a.get('n')} "
        f"hit10={a.get('hit_10_pct')}% realized_wr={a.get('realized_win_pct')}% "
        f"avg={a.get('avg_realized')} focus={payload['focus'].get('n')} "
        f"watch_only={payload['watch_only'].get('n')}"
    )
    print(f"wrote {OUT_JSON}")


if __name__ == "__main__":
    main()
