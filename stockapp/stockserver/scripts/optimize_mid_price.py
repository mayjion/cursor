#!/usr/bin/env python3
"""次日均价(H+L)/2 入场 + 缩短持有窗 + 过滤条件探测。"""
from __future__ import annotations

import json
import statistics
from itertools import product
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
OUT_DIR = ROOT / "data" / "rule_validation"
BAR_DIR = OUT_DIR / "cache_bars"
FLOW_DIR = OUT_DIR / "cache_flows"
UNIVERSE = OUT_DIR / "universe_cache.json"
OUT = OUT_DIR / "mid_price_optimize.json"

W = 10
MAX_FWD = 10
TARGET = 0.10
FLOOR = 0.08
MIN_N = 12
PREF_N = 20


def is_limit_up(chg: float, code: str) -> bool:
    c = str(code).zfill(6)
    if c.startswith(("300", "301", "688", "689")):
        return chg >= 19.5
    return chg >= 9.7


def mid_px(bar: dict[str, Any]) -> float:
    h = float(bar.get("high") or 0)
    lo = float(bar.get("low") or 0)
    if h > 0 and lo > 0:
        return (h + lo) / 2.0
    c = float(bar.get("close") or 0)
    return c


def load_universe() -> dict[str, dict[str, Any]]:
    raw = json.loads(UNIVERSE.read_text(encoding="utf-8"))
    out: dict[str, dict[str, Any]] = {}
    for row in raw.get("rows") or []:
        code = str(row.get("code") or "").zfill(6)
        out[code] = row
    return out


def extract_features(
    *,
    code: str,
    name: str,
    market_cap_yi: float,
    bars: list[dict[str, Any]],
    i: int,
    flows: dict[str, float],
) -> dict[str, Any] | None:
    if "ST" in (name or "").upper() or code.startswith(("4", "8")):
        return None
    if market_cap_yi < 100:
        return None
    sig = bars[i]
    chg = float(sig.get("change_pct") or 0)
    if not is_limit_up(chg, code):
        return None
    pre = bars[i - W : i]
    if len(pre) < W:
        return None
    fwd = bars[i + 1 : i + 1 + MAX_FWD]
    if len(fwd) < MAX_FWD:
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
    chain = prev5[-1:] + near5
    up_days = sum(1 for j in range(1, len(chain)) if chain[j] > chain[j - 1])
    pulse = False
    for j, v in enumerate(vols):
        if v > 3.0 * ma_prev:
            after = vols[j + 1 : j + 3]
            if after and (sum(after) / len(after)) < 1.1 * ma_prev:
                pulse = True
                break
    flow_vals: list[float] = []
    for b in pre:
        d = str(b.get("date") or "")
        if d not in flows:
            return None
        flow_vals.append(float(flows[d]))
    flow_sum = sum(flow_vals)
    flow_prev5 = sum(flow_vals[:5])
    flow_near5 = sum(flow_vals[5:])
    mcap_yuan = market_cap_yi * 1e8
    flow_to_mcap = flow_sum / mcap_yuan if mcap_yuan > 0 else 0.0
    t1 = fwd[0]
    entry_mid = mid_px(t1)
    entry_low = float(t1.get("low") or 0)
    entry_open = float(t1.get("open") or 0)
    entry_close = float(t1.get("close") or 0)
    if min(entry_mid, entry_low, entry_open, entry_close) <= 0:
        return None
    mids = [mid_px(b) for b in fwd]
    highs = [float(b.get("high") or 0) for b in fwd]
    lows = [float(b.get("low") or 0) for b in fwd]
    opens = [float(b.get("open") or 0) for b in fwd]
    closes = [float(b.get("close") or 0) for b in fwd]
    consec = 1
    for j in range(i - 1, -1, -1):
        if is_limit_up(float(bars[j].get("change_pct") or 0), code):
            consec += 1
        else:
            break
    zt_close = float(sig.get("close") or 0)
    t1_gap = (entry_open / zt_close - 1.0) if zt_close > 0 else 0.0
    pre_close = float(pre[-1].get("close") or 0) if pre else 0.0
    pre5_close = float(pre[0].get("close") or 0) if pre else 0.0
    pre_ret_5 = (pre_close / pre5_close - 1.0) if pre5_close > 0 else 0.0
    sig_vol = float(sig.get("volume") or 0)
    zt_vol_ratio = sig_vol / ma_near if ma_near > 0 else 0.0
    cc = str(code).zfill(6)
    if cc.startswith(("300", "301")):
        board = "cyb"
    elif cc.startswith(("688", "689")):
        board = "kcb"
    else:
        board = "main"
    return {
        "code": code,
        "name": name,
        "signal_date": str(sig.get("date") or ""),
        "buy_date": str(t1.get("date") or ""),
        "market_cap_yi": round(market_cap_yi, 2),
        "vol_ratio": round(vol_ratio, 3),
        "up_days": up_days,
        "pulse": pulse,
        "flow_sum": round(flow_sum, 2),
        "flow_near5": round(flow_near5, 2),
        "flow_prev5": round(flow_prev5, 2),
        "flow_accel": flow_near5 >= flow_prev5,
        "flow_to_mcap": round(flow_to_mcap, 6),
        "entry_mid": round(entry_mid, 4),
        "entry_low": round(entry_low, 4),
        "mids": mids,
        "highs": highs,
        "lows": lows,
        "opens": opens,
        "closes": closes,
        "consec": consec,
        "t1_gap": round(t1_gap, 4),
        "pre_ret_5": round(pre_ret_5, 4),
        "zt_vol_ratio": round(zt_vol_ratio, 3),
        "board": board,
    }


def first_hit(entry: float, marks: list[float], *, start: int, end: int) -> int | None:
    """1-based day index in [start, end]."""
    for d in range(start, end + 1):
        if marks[d - 1] >= entry * (1 + TARGET):
            return d
    return None


def hit_stats(rows: list[dict[str, Any]], *, field: str, start: int, days: int) -> dict[str, Any]:
    n = len(rows)
    if n == 0:
        return {"n": 0}
    hits: list[int] = []
    timeout_rets: list[float] = []
    realized: list[float] = []
    for r in rows:
        marks = r[field]
        entry = r["entry_mid"]
        hit = first_hit(entry, marks, start=start, end=days)
        last_close = r["closes"][days - 1]
        d_ret = last_close / entry - 1.0
        if hit is not None:
            hits.append(hit)
            realized.append(TARGET)
        else:
            timeout_rets.append(d_ret)
            realized.append(d_ret)
    nh = len(hits)
    win = sum(1 for x in realized if x > 0)
    return {
        "n": n,
        "hit_n": nh,
        "hit_pct": round(nh / n * 100, 1),
        "win_pct": round(win / n * 100, 1),
        "avg_realized": round(statistics.mean(realized), 4),
        "median_realized": round(statistics.median(realized), 4),
        "avg_hold_hit": round(statistics.mean(hits), 2) if hits else None,
        "timed_n": n - nh,
        "avg_timed": round(statistics.mean(timeout_rets), 4) if timeout_rets else None,
        "avg_lose": round(
            statistics.mean([x for x in realized if x < 0]), 4
        )
        if any(x < 0 for x in realized)
        else None,
    }


def apply_rule(rows: list[dict[str, Any]], rule: dict[str, Any]) -> list[dict[str, Any]]:
    out = []
    for r in rows:
        if r["flow_sum"] <= 0 and rule.get("flow_pos", True):
            continue
        if r["flow_to_mcap"] < float(rule["flow"]):
            continue
        if r["vol_ratio"] < float(rule["vol_min"]):
            continue
        vmax = float(rule.get("vol_max") or 0)
        if vmax > 0 and r["vol_ratio"] > vmax:
            continue
        if r["up_days"] < int(rule["up_days"]):
            continue
        if rule.get("no_pulse") and r["pulse"]:
            continue
        if rule.get("accel") and not r["flow_accel"]:
            continue
        out.append(r)
    return out


def label_rule(rule: dict[str, Any]) -> str:
    parts = [f"flow≥{rule['flow']*100:.1f}%", f"vol≥{rule['vol_min']}"]
    if rule.get("vol_max"):
        parts[-1] = f"vol∈[{rule['vol_min']},{rule['vol_max']}]"
    parts.append(f"放量天数≥{rule['up_days']}")
    if rule.get("no_pulse"):
        parts.append("剔脉冲")
    if rule.get("accel"):
        parts.append("近5资金≥前5")
    return " · ".join(parts)


def main() -> None:
    universe = load_universe()
    raw_rows: list[dict[str, Any]] = []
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
            if feat:
                raw_rows.append(feat)
    uniq: dict[tuple[str, str], dict[str, Any]] = {}
    for r in raw_rows:
        uniq[(r["code"], r["signal_date"])] = r
    base = list(uniq.values())

    current = {
        "flow": 0.005,
        "vol_min": 1.1,
        "vol_max": 0,
        "up_days": 3,
        "no_pulse": True,
        "accel": False,
        "flow_pos": True,
    }
    cur_rows = apply_rule(base, current)

    windows = [2, 3, 5, 7, 10]
    current_by_window = {}
    for d in windows:
        current_by_window[str(d)] = {
            "mid_to_mid": hit_stats(cur_rows, field="mids", start=2, days=d),
            "mid_to_high": hit_stats(cur_rows, field="highs", start=1, days=d),
        }

    # 相对最低价：均价溢价
    prem = [(r["entry_mid"] / r["entry_low"] - 1) for r in cur_rows]
    premium = {
        "n_current": len(cur_rows),
        "n_limitup_with_flow": len(base),
        "avg_mid_vs_low": round(statistics.mean(prem), 4) if prem else 0,
        "median_mid_vs_low": round(statistics.median(prem), 4) if prem else 0,
    }

    # 探测：在均价→均价、短窗口上找更好过滤
    flow_grid = [0.005, 0.008, 0.01, 0.012]
    vol_grid = [(1.1, 0), (1.2, 0), (1.3, 0), (1.2, 1.6), (1.2, 1.8)]
    up_grid = [3, 4]
    accel_grid = [False, True]
    pulse_grid = [True]
    probes: list[dict[str, Any]] = []
    for days, flow, (vmin, vmax), up, accel, nop in product(
        [3, 5, 7], flow_grid, vol_grid, up_grid, accel_grid, pulse_grid
    ):
        rule = {
            "flow": flow,
            "vol_min": vmin,
            "vol_max": vmax,
            "up_days": up,
            "no_pulse": nop,
            "accel": accel,
            "flow_pos": True,
        }
        rows = apply_rule(base, rule)
        st = hit_stats(rows, field="mids", start=2, days=days)
        if st["n"] < MIN_N:
            continue
        probes.append(
            {
                "days": days,
                "label": label_rule(rule),
                "rule": {k: rule[k] for k in ("flow", "vol_min", "vol_max", "up_days", "accel")},
                **st,
                "score": round(
                    st["hit_pct"]
                    + (5 if st["n"] >= PREF_N else 0)
                    + max(0, 10 - days),  # 偏好更短窗口
                    2,
                ),
            }
        )

    probes.sort(key=lambda x: (-x["hit_pct"], -x["n"], x["days"]))
    # 每个窗口取前 8
    by_day: dict[str, list] = {}
    for p in probes:
        by_day.setdefault(str(p["days"]), []).append(p)
    top_by_day = {d: v[:8] for d, v in by_day.items()}

    # 推荐：n>=20 时命中率最高，窗口尽量短
    eligible = [p for p in probes if p["n"] >= PREF_N]
    recommend = None
    if eligible:
        eligible.sort(key=lambda x: (-x["hit_pct"], x["days"], -x["n"]))
        recommend = eligible[0]

    payload = {
        "note": "入场=次日(最高+最低)/2；均价涨幅从次次日开始算（买入日均价即成本）。止盈=均价触及+10%；未触及则窗口末日收盘了结。",
        "premium": premium,
        "current_rule": label_rule(current),
        "current_by_window": current_by_window,
        "recommend": recommend,
        "top_by_day": top_by_day,
        "date_min": min((r["signal_date"] for r in cur_rows), default=None),
        "date_max": max((r["signal_date"] for r in cur_rows), default=None),
    }
    OUT.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
    print("base", len(base), "current", len(cur_rows))
    for d in windows:
        a = current_by_window[str(d)]["mid_to_mid"]
        b = current_by_window[str(d)]["mid_to_high"]
        print(
            f"  {d}d  mid→mid hit={a['hit_pct']}% n={a['n']} avg={a['avg_realized']}"
            f"  | mid→high hit={b['hit_pct']}% avg={b['avg_realized']}"
        )
    if recommend:
        print("recommend", recommend["days"], "d", recommend["hit_pct"], recommend["n"], recommend["label"])
    print("wrote", OUT)


if __name__ == "__main__":
    main()
