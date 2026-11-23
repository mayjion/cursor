#!/usr/bin/env python3
"""同一批观察池信号，对比次日最低价 / 开盘 / 尾盘 的成功率与已实现涨幅。"""
from __future__ import annotations

import json
import statistics
import sys
from pathlib import Path
from typing import Any

sys.path.insert(0, str(Path(__file__).resolve().parent))

from backtest_watch_pool import (
    BAR_DIR,
    CFG,
    FLOW_DIR,
    load_universe,
    mean,
    passes_hard_filters,
    pct,
    summarize,
)

OUT = Path(__file__).resolve().parents[1] / "data" / "rule_validation" / "entry_price_compare.json"
TARGET = float(CFG["target_ret"])
FLOOR = float(CFG["floor_ret"])
FWD = int(CFG["forward_days"])
W = int(CFG["flow_window"])


def _px(bar: dict[str, Any], field: str) -> float:
    return float(bar.get(field) or 0)


def simulate(
    *,
    entry: float,
    tp_bars: list[dict[str, Any]],
    timeout_bar: dict[str, Any],
    tp_field: str,
) -> dict[str, Any] | None:
    if entry <= 0 or not tp_bars:
        return None
    hit_day: int | None = None
    max_mark = 0.0
    for d, bar in enumerate(tp_bars, start=1):
        mark = _px(bar, tp_field)
        max_mark = max(max_mark, mark)
        if hit_day is None and mark >= entry * (1 + TARGET):
            hit_day = d
    timeout_px = _px(timeout_bar, "close")
    max_ret = max_mark / entry - 1.0
    d10_ret = timeout_px / entry - 1.0 if timeout_px > 0 else 0.0
    if hit_day is not None:
        realized = TARGET
        reason = "target"
        hold = hit_day
    else:
        realized = d10_ret
        reason = "d10_close"
        hold = len(tp_bars)
    return {
        "realized_ret": round(realized, 4),
        "exit_reason": reason,
        "hold_days": hold,
        "hit_target": hit_day is not None,
        "hit_floor": max_ret >= FLOOR,
        "max_high_ret": round(max_ret, 4),
        "d10_close_ret": round(d10_ret, 4),
        "entry": round(entry, 4),
    }


def collect_signals() -> list[dict[str, Any]]:
    universe = load_universe()
    rows: list[dict[str, Any]] = []
    for bar_path in sorted(BAR_DIR.glob("*.json")):
        code = bar_path.stem.zfill(6)
        flow_path = FLOW_DIR / f"{code}.json"
        if not flow_path.exists():
            continue
        bars = json.loads(bar_path.read_text(encoding="utf-8"))
        flows_raw = json.loads(flow_path.read_text(encoding="utf-8"))
        if not isinstance(bars, list) or len(bars) < W + FWD + 3:
            continue
        flows = {str(k): float(v) for k, v in flows_raw.items()}
        meta = universe.get(code) or {}
        name = str(meta.get("name") or code)
        mcap = float(meta.get("market_cap_yi") or 0)
        for i in range(W, len(bars) - FWD - 1):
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
            t1 = bars[i + 1]
            hold_incl = bars[i + 1 : i + 1 + FWD]  # T+1..T+10
            hold_after = bars[i + 2 : i + 2 + FWD]  # T+2..T+11
            if len(hold_incl) < FWD or len(hold_after) < FWD:
                continue
            low = _px(t1, "low")
            opn = _px(t1, "open")
            cls = _px(t1, "close")
            if min(low, opn, cls) <= 0:
                continue
            rows.append(
                {
                    "code": code,
                    "name": name,
                    "pool": info["pool"],
                    "signal_date": str(bars[i].get("date") or ""),
                    "buy_date": str(t1.get("date") or ""),
                    "low": low,
                    "open": opn,
                    "close": cls,
                    "open_vs_low": round(opn / low - 1, 4),
                    "close_vs_low": round(cls / low - 1, 4),
                    "t1_range": round(( _px(t1, "high") - low) / low, 4) if low else 0,
                    "hold_incl": hold_incl,
                    "hold_after": hold_after,
                    "timeout_incl": hold_incl[-1],
                    "timeout_after": hold_after[-1],
                }
            )
    uniq: dict[tuple[str, str], dict[str, Any]] = {}
    for r in rows:
        uniq[(r["code"], r["signal_date"])] = r
    return list(uniq.values())


def pack(signals: list[dict[str, Any]], key: str) -> list[dict[str, Any]]:
    out = []
    for s in signals:
        sim = s[key]
        if not sim:
            continue
        out.append(
            {
                "code": s["code"],
                "name": s["name"],
                "pool": s["pool"],
                "signal_date": s["signal_date"],
                **sim,
            }
        )
    return out


def main() -> None:
    signals = collect_signals()
    for s in signals:
        s["low_high"] = simulate(
            entry=s["low"],
            tp_bars=s["hold_incl"],
            timeout_bar=s["timeout_incl"],
            tp_field="high",
        )
        s["open_high"] = simulate(
            entry=s["open"],
            tp_bars=s["hold_incl"],
            timeout_bar=s["timeout_incl"],
            tp_field="high",
        )
        s["close_high"] = simulate(
            entry=s["close"],
            tp_bars=s["hold_after"],
            timeout_bar=s["timeout_after"],
            tp_field="high",
        )
        s["low_close"] = simulate(
            entry=s["low"],
            tp_bars=s["hold_incl"],
            timeout_bar=s["timeout_incl"],
            tp_field="close",
        )
        s["open_close"] = simulate(
            entry=s["open"],
            tp_bars=s["hold_incl"],
            timeout_bar=s["timeout_incl"],
            tp_field="close",
        )
        s["close_close"] = simulate(
            entry=s["close"],
            tp_bars=s["hold_after"],
            timeout_bar=s["timeout_after"],
            tp_field="close",
        )

    variants = {
        "low_high": "次日最低价买入 · 盘中高点止盈（现口径，偏乐观）",
        "open_high": "次日开盘买入 · 盘中高点止盈",
        "close_high": "次日尾盘买入 · 之后盘中高点止盈",
        "low_close": "次日最低价买入 · 尾盘价触及才止盈",
        "open_close": "次日开盘买入 · 尾盘价触及才止盈",
        "close_close": "次日尾盘买入 · 之后尾盘价触及才止盈",
    }
    summaries = {k: summarize(pack(signals, k)) for k in variants}

    # 相对最低价的成本溢价
    open_prem = [s["open_vs_low"] for s in signals]
    close_prem = [s["close_vs_low"] for s in signals]

    # 配对：同一笔从最低价换成开盘/尾盘，实现收益差
    def deltas(a: str, b: str) -> dict[str, Any]:
        xs = []
        better = 0
        worse = 0
        same = 0
        for s in signals:
            ra = s[a]["realized_ret"]
            rb = s[b]["realized_ret"]
            xs.append(rb - ra)
            if rb > ra + 1e-9:
                better += 1
            elif rb < ra - 1e-9:
                worse += 1
            else:
                same += 1
        return {
            "avg_delta": mean(xs),
            "median_delta": round(statistics.median(xs), 4) if xs else 0,
            "better_n": better,
            "worse_n": worse,
            "same_n": same,
        }

    payload = {
        "n": len(signals),
        "date_min": min(s["signal_date"] for s in signals) if signals else None,
        "date_max": max(s["signal_date"] for s in signals) if signals else None,
        "premium": {
            "avg_open_vs_low": mean(open_prem),
            "median_open_vs_low": round(statistics.median(open_prem), 4),
            "avg_close_vs_low": mean(close_prem),
            "median_close_vs_low": round(statistics.median(close_prem), 4),
            "open_more_than_3pct": pct(sum(1 for x in open_prem if x >= 0.03), len(signals)),
            "close_more_than_3pct": pct(sum(1 for x in close_prem if x >= 0.03), len(signals)),
        },
        "variants": {k: {"label": variants[k], **summaries[k]} for k in variants},
        "vs_low_high": {
            "open_high": deltas("low_high", "open_high"),
            "close_high": deltas("low_high", "close_high"),
            "open_close": deltas("low_high", "open_close"),
            "close_close": deltas("low_high", "close_close"),
        },
    }
    OUT.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"n={payload['n']}")
    for k, lab in variants.items():
        s = summaries[k]
        print(
            f"{k:12} hit10={s['hit_10_pct']:5}% wr={s['realized_win_pct']:5}% "
            f"avg={s['avg_realized']:+.4f} med={s['median_realized']:+.4f}  {lab}"
        )
    print("premium open", payload["premium"]["avg_open_vs_low"], "close", payload["premium"]["avg_close_vs_low"])
    print("wrote", OUT)


if __name__ == "__main__":
    main()
