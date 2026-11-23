#!/usr/bin/env python3
"""扩大资金流覆盖 + 补齐市值池，再验一年分位≤30%。"""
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
from optimize_mid_price import (  # noqa: E402
    BAR_DIR,
    FLOW_DIR,
    W,
    extract_features,
    is_limit_up,
    load_universe,
)
from price_pct_1y import LOOKBACK, MIN_BARS, hist_pos  # noqa: E402
from validate_limitup_rules import (  # noqa: E402
    BAR_CACHE_DIR,
    FLOW_CACHE_DIR,
    HEADERS,
    _cache_save,
    _f,
    _secid,
    fetch_flows,
    fetch_klines,
    fetch_large_cap_universe,
)

OUT = Path(__file__).resolve().parents[1] / "data" / "rule_validation" / "price_pct_1y_expanded.json"
FOCUS = {
    "flow": 0.015,
    "vol_min": 1.2,
    "vol_max": 2.2,
    "up_days": 3,
    "no_pulse": True,
    "accel": True,
    "flow_pos": True,
}
CONC = 3


async def fetch_flow_em(client: httpx.AsyncClient, code: str, *, limit: int) -> dict[str, float]:
    out: dict[str, float] = {}
    for host in (
        "https://push2his.eastmoney.com",
        "https://push2delay.eastmoney.com",
    ):
        try:
            resp = await client.get(
                f"{host}/api/qt/stock/fflow/daykline/get",
                params={
                    "lmt": str(limit),
                    "klt": "101",
                    "secid": _secid(code),
                    "fields1": "f1,f2,f3,f7",
                    "fields2": "f51,f52,f53,f54,f55,f56,f57,f58,f59,f60,f61,f62,f63,f64,f65",
                    "ut": "b2884a393a59ad64002292a3e90d46a5",
                },
                timeout=30.0,
            )
            resp.raise_for_status()
            klines = (resp.json().get("data") or {}).get("klines") or []
            for line in klines:
                if not isinstance(line, str):
                    continue
                p = line.split(",")
                if len(p) < 2:
                    continue
                v = _f(p[1])
                if v is not None:
                    out[p[0]] = v
            if out:
                return out
        except Exception:  # noqa: BLE001
            continue
    return out


async def expand() -> dict[str, Any]:
    async with httpx.AsyncClient(headers=HEADERS, timeout=30.0) as client:
        universe = await fetch_large_cap_universe(client, min_yi=100.0, pages=8)
        cached = {p.stem.zfill(6) for p in BAR_CACHE_DIR.glob("*.json")}
        missing = [
            str(s["code"]).zfill(6)
            for s in universe
            if str(s["code"]).zfill(6) not in cached
            and not str(s["code"]).startswith(("4", "8"))
        ]
        flow_need = []
        for p in FLOW_CACHE_DIR.glob("*.json"):
            try:
                n = len(json.loads(p.read_text(encoding="utf-8")))
            except Exception:  # noqa: BLE001
                n = 0
            if n < 350:
                flow_need.append(p.stem.zfill(6))
        extra_flow = [c for c in cached if not (FLOW_CACHE_DIR / f"{c}.json").exists()]
        flow_need = sorted(set(flow_need + extra_flow + missing))
        print(f"universe={len(universe)} bars={len(cached)} missing={len(missing)} flow_need={len(flow_need)}")

        sem = asyncio.Semaphore(CONC)
        bar_ok = flow_ok = fail = 0

        async def one(code: str, *, need_bar: bool) -> None:
            nonlocal bar_ok, flow_ok, fail
            async with sem:
                try:
                    if need_bar:
                        bp = BAR_CACHE_DIR / f"{code}.json"
                        if bp.exists():
                            try:
                                n = len(json.loads(bp.read_text(encoding="utf-8")))
                            except Exception:  # noqa: BLE001
                                n = 0
                            if n < 300:
                                bp.unlink()
                                await fetch_klines(client, code, limit=520)
                                bar_ok += 1
                        else:
                            await fetch_klines(client, code, limit=520)
                            bar_ok += 1
                        await asyncio.sleep(0.08)
                    fp = FLOW_CACHE_DIR / f"{code}.json"
                    if fp.exists():
                        fp.unlink()
                    flows = await fetch_flow_em(client, code, limit=500)
                    if len(flows) < 200:
                        flows = await fetch_flows(client, code, limit=420)
                    if len(flows) >= 200:
                        _cache_save(fp, flows)
                        flow_ok += 1
                    else:
                        fail += 1
                        print(f"  short flow {code} n={len(flows)}")
                    if (bar_ok + flow_ok) % 50 == 0:
                        print(f"  bar_ok={bar_ok} flow_ok={flow_ok} fail={fail}")
                except Exception as exc:  # noqa: BLE001
                    fail += 1
                    print(f"  FAIL {code} {exc}")
                await asyncio.sleep(0.06)

        await asyncio.gather(*(one(c, need_bar=True) for c in missing))
        rest = [c for c in flow_need if c not in set(missing)]
        await asyncio.gather(*(one(c, need_bar=False) for c in rest))

        flens = []
        for p in FLOW_CACHE_DIR.glob("*.json"):
            try:
                flens.append(len(json.loads(p.read_text(encoding="utf-8"))))
            except Exception:  # noqa: BLE001
                pass
        return {
            "missing_fetched": bar_ok,
            "flow_ok": flow_ok,
            "fail": fail,
            "bars": len(list(BAR_CACHE_DIR.glob("*.json"))),
            "flows": len(flens),
            "flow_median": int(statistics.median(flens)) if flens else 0,
            "flow_min": min(flens) if flens else 0,
            "flow_max": max(flens) if flens else 0,
        }


def collect_with_flow() -> list[dict[str, Any]]:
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
            pos = hist_pos(bars, i)
            if not pos:
                continue
            zt = float(bars[i].get("close") or 0)
            t1 = bars[i + 1]
            if zt <= 0:
                continue
            feat["zt_close"] = zt
            feat["t1_open"] = float(t1.get("open") or 0)
            feat["t1_low"] = float(t1.get("low") or 0)
            feat["px_rank"] = pos["rank"]
            feat["px_range"] = pos["range_pos"]
            raw.append(feat)
    uniq: dict[tuple[str, str], dict[str, Any]] = {}
    for r in raw:
        uniq[(r["code"], r["signal_date"])] = r
    return list(uniq.values())


def collect_bars_only() -> list[dict[str, Any]]:
    """不要求资金流，尽量放大一年分位样本。"""
    universe = load_universe()
    raw: list[dict[str, Any]] = []
    for bar_path in sorted(BAR_DIR.glob("*.json")):
        code = bar_path.stem.zfill(6)
        bars = json.loads(bar_path.read_text(encoding="utf-8"))
        meta = universe.get(code) or {}
        name = str(meta.get("name") or code)
        mcap = float(meta.get("market_cap_yi") or 0)
        if mcap < 100 or "ST" in (name or "").upper() or code.startswith(("4", "8")):
            continue
        if not isinstance(bars, list) or len(bars) < LOOKBACK + 12:
            continue
        for i in range(LOOKBACK, len(bars) - 10):
            if not is_limit_up(float(bars[i].get("change_pct") or 0), code):
                continue
            pos = hist_pos(bars, i)
            if not pos:
                continue
            t1 = bars[i + 1]
            zt = float(bars[i].get("close") or 0)
            fwd = bars[i + 1 : i + 11]
            if zt <= 0 or len(fwd) < 10:
                continue
            feat = {
                "code": code,
                "name": name,
                "signal_date": str(bars[i].get("date") or ""),
                "market_cap_yi": mcap,
                "zt_close": zt,
                "t1_open": float(t1.get("open") or 0),
                "t1_low": float(t1.get("low") or 0),
                "highs": [float(b.get("high") or 0) for b in fwd],
                "closes": [float(b.get("close") or 0) for b in fwd],
                "lows": [float(b.get("low") or 0) for b in fwd],
                "px_rank": pos["rank"],
                "px_range": pos["range_pos"],
            }
            raw.append(feat)
    uniq: dict[tuple[str, str], dict[str, Any]] = {}
    for r in raw:
        uniq[(r["code"], r["signal_date"])] = r
    return list(uniq.values())


def pack(name: str, rows: list[dict[str, Any]]) -> dict[str, Any]:
    st = eval_exits(rows, k=1.0, days=10, target=0.09)
    rec: dict[str, Any] = {
        "name": name,
        "signals": len(rows),
        "date_min": min((r["signal_date"] for r in rows), default=None),
        "date_max": max((r["signal_date"] for r in rows), default=None),
    }
    if st:
        rec["bt"] = st
        return rec
    rets: list[float] = []
    hits = 0
    for r in rows:
        entry = fill_entry(r, 1.0)
        if entry is None:
            continue
        hit = any(h >= entry * 1.09 for h in r["highs"][:10])
        if hit:
            hits += 1
            rets.append(0.09)
        else:
            rets.append(r["closes"][9] / entry - 1.0)
    rec["bt"] = {
        "signals": len(rows),
        "filled": len(rets),
        "fill_pct": round(len(rets) / len(rows) * 100, 1) if rows else 0,
        "hit_pct": round(hits / len(rets) * 100, 1) if rets else 0,
        "avg_realized": round(statistics.mean(rets), 4) if rets else None,
        "small_n": True,
    }
    return rec


def eval_all() -> dict[str, Any]:
    with_flow = collect_with_flow()
    bars_only = collect_bars_only()
    focus = apply_rule(with_flow, FOCUS)
    rows = [
        pack("有资金流的全部涨停", with_flow),
        pack("现行重点池", focus),
        pack("重点 AND 分位≤30%", [r for r in focus if r["px_rank"] <= 0.30]),
        pack("重点 AND 分位≤40%", [r for r in focus if r["px_rank"] <= 0.40]),
        pack("有资金流 AND 分位≤30%", [r for r in with_flow if r["px_rank"] <= 0.30]),
        pack("flow≥0.5% AND 分位≤30%", apply_rule(
            [r for r in with_flow if r["px_rank"] <= 0.30],
            {**FOCUS, "flow": 0.005, "vol_min": 1.1, "vol_max": 0, "accel": False},
        )),
        pack("flow≥1.0% AND 分位≤30%", apply_rule(
            [r for r in with_flow if r["px_rank"] <= 0.30],
            {**FOCUS, "flow": 0.010, "vol_min": 1.1, "vol_max": 0, "accel": False},
        )),
        pack("仅K线全部涨停", bars_only),
        pack("仅K线 AND 分位≤30%", [r for r in bars_only if r["px_rank"] <= 0.30]),
        pack("仅K线 AND 高低点≤30%", [r for r in bars_only if r["px_range"] <= 0.30]),
        pack("仅K线 AND 分位>70%", [r for r in bars_only if r["px_rank"] > 0.70]),
    ]
    for r in rows:
        bt = r["bt"]
        print(
            f"{r['name']:28} sig={r['signals']:4} filled={bt.get('filled')} "
            f"avg={bt.get('avg_realized')} hit={bt.get('hit_pct')} "
            f"{r['date_min']}~{r['date_max']}"
        )
    return {
        "n_with_flow": len(with_flow),
        "n_bars_only": len(bars_only),
        "n_focus": len(focus),
        "date_flow": [
            min((r["signal_date"] for r in with_flow), default=None),
            max((r["signal_date"] for r in with_flow), default=None),
        ],
        "date_bars": [
            min((r["signal_date"] for r in bars_only), default=None),
            max((r["signal_date"] for r in bars_only), default=None),
        ],
        "rows": rows,
    }


async def main() -> None:
    meta = await expand()
    print("expand", meta)
    result = eval_all()
    payload = {"expand": meta, **result}
    OUT.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
    print("wrote", OUT)


if __name__ == "__main__":
    asyncio.run(main())
