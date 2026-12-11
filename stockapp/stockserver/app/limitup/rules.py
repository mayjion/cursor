"""涨停观察榜规则（方案乙′：低开买开盘，否则挂-2%）。"""
from __future__ import annotations

from dataclasses import asdict, dataclass
from typing import Any


def is_limit_up(chg: float, code: str) -> bool:
    c = str(code).zfill(6)
    if c.startswith(("300", "301", "688", "689")):
        return chg >= 19.5
    if c.startswith(("4", "8", "92")):
        return chg >= 29.5
    return chg >= 9.7


def _f(v: Any) -> float | None:
    if v is None or v == "" or v == "-":
        return None
    try:
        return float(v)
    except (TypeError, ValueError):
        return None


def pullback_limit_price(cfg: dict[str, Any], signal_close: float | None) -> float | None:
    """不低开时的限价挂单价 = 涨停收盘 × (1 + entry_pullback_disc)。"""
    if signal_close is None or signal_close <= 0:
        return None
    mode = str(cfg.get("entry_mode") or "t1_low_open_else_pullback")
    if mode in {"t1_low_open_else_pullback", "plan_b2"}:
        disc = cfg.get("entry_pullback_disc")
        disc_f = float(-0.02 if disc is None else disc)
        return round(signal_close * (1.0 + disc_f), 4)
    if mode in {"t1_pullback_yclose", "plan_b"}:
        disc_f = float(cfg.get("entry_pullback_disc") or 0.0)
        return round(signal_close * (1.0 + disc_f), 4)
    return round(signal_close, 4)


def five_year_percentile(bars: list[dict[str, Any]], signal_index: int) -> dict[str, Any]:
    """涨停日收盘在此前 5 个自然年日收盘中的分位。数据不够则 ok 为 False。"""
    from datetime import date

    if signal_index < 0 or signal_index >= len(bars):
        return {"ok": False, "reason": "信号日索引无效", "pct": None, "bars": 0}
    sig = bars[signal_index]
    raw_day = str(sig.get("trade_date") or sig.get("date") or "")[:10]
    close = _f(sig.get("close"))
    try:
        end = date.fromisoformat(raw_day)
    except ValueError:
        return {"ok": False, "reason": "涨停日无法解析", "pct": None, "bars": 0}
    if close is None or close <= 0:
        return {"ok": False, "reason": "涨停价无效", "pct": None, "bars": 0}
    month = end.month - 11
    year = end.year - 4
    if month <= 0:
        month += 12
        year -= 1
    earliest = date(year, month, min(end.day, 28))
    window_start = date(end.year - 5, end.month, min(end.day, 28))
    closes: list[float] = []
    first: date | None = None
    for bar in bars[:signal_index]:
        raw = str(bar.get("trade_date") or bar.get("date") or "")[:10]
        try:
            day = date.fromisoformat(raw)
        except ValueError:
            continue
        if day < window_start or day >= end:
            continue
        price = _f(bar.get("close"))
        if price is None or price <= 0:
            continue
        closes.append(price)
        if first is None or day < first:
            first = day
    if first is None or first > earliest or len(closes) < 900:
        return {
            "ok": False,
            "reason": "近 5 年收盘不足",
            "pct": None,
            "bars": len(closes),
            "close": close,
            "signal_date": raw_day,
        }
    pct = sum(item <= close for item in closes) / len(closes) * 100.0
    return {
        "ok": pct <= 20.0 + 1e-8,
        "reason": "ok" if pct <= 20.0 + 1e-8 else f"分位{pct:.1f}%>20%",
        "pct": round(pct, 2),
        "bars": len(closes),
        "close": round(close, 4),
        "signal_date": raw_day,
    }


def build_entry_hint(cfg: dict[str, Any], *, signal_close: float | None = None) -> str:
    """按 entry_mode 生成可执行入场说明。"""
    mode = str(cfg.get("entry_mode") or "t1_low_open_else_pullback")
    hold = int(cfg.get("max_hold_days") or cfg.get("forward_days") or 7)
    target = float(cfg.get("target_ret") or 0.05)
    floor = float(cfg.get("floor_ret") or target)
    stop = float(cfg.get("stop_loss_ret") or -0.05)
    label = str(cfg.get("entry_label") or "").strip()
    disc = float(cfg.get("entry_pullback_disc") or -0.02)
    lim = pullback_limit_price(cfg, signal_close)
    px = f"{lim:.2f}" if lim and lim > 0 else f"涨停收盘×{1+disc:.2f}"

    exit_bit = (
        f"止盈≥{target:.0%}、止损{stop:.0%}、最长{hold}日未达标收盘离场"
        + (f"（研究底线{floor:.0%}）" if abs(floor - target) > 1e-9 else "")
    )

    if mode in {"t1_low_open_else_pullback", "plan_b2"}:
        return (
            f"次日低开则买开盘；不低开则限价挂{px}（收盘{disc:.0%}），"
            f"触及才买、不触及空仓；{exit_bit}"
        )
    if mode in {"t1_pullback_yclose", "plan_b"}:
        close_px = f"{signal_close:.2f}" if signal_close and signal_close > 0 else "涨停收盘价"
        return (
            f"次日限价挂{close_px}（涨停收盘价），回撤触及才买、不触及则空仓；{exit_bit}"
        )
    if mode == "t1_open":
        return f"次日开盘买入；{exit_bit}"
    if label:
        return f"{label}；{exit_bit}"
    return f"涨停次日最低价（研究口径）；{exit_bit}"


@dataclass
class LimitupEval:
    ok: bool
    pool: str | None  # watch | focus | None
    reason: str
    code: str
    name: str
    signal_date: str
    market_cap_yi: float
    signal_chg: float
    signal_close: float | None
    limit_price: float | None  # 不低开时的限价挂单价（乙′=收盘×0.98）
    flow_sum_10: float
    flow_near5: float
    flow_prev5: float
    flow_to_mcap: float
    vol_ma_ratio: float
    up_days: int
    entry_mode: str
    entry_hint: str
    target_ret: float
    floor_ret: float
    score: float

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


def evaluate_limitup_bar(
    *,
    code: str,
    name: str,
    market_cap_yi: float,
    bars: list[dict[str, Any]],
    flows: dict[str, float],
    cfg: dict[str, Any],
    signal_index: int | None = None,
) -> LimitupEval:
    """对某根K线作为涨停信号日做过滤。默认取最后一根可完整评估的 bar。"""
    w = int(cfg.get("flow_window") or 10)
    target = float(cfg.get("target_ret") or 0.05)
    floor = float(cfg.get("floor_ret") or target)
    entry_mode = str(cfg.get("entry_mode") or "t1_low_open_else_pullback")
    entry_hint = build_entry_hint(cfg)

    def fail(reason: str, **extra: Any) -> LimitupEval:
        sc = _f(extra.get("signal_close"))
        return LimitupEval(
            ok=False,
            pool=None,
            reason=reason,
            code=code,
            name=name,
            signal_date=str(extra.get("signal_date") or ""),
            market_cap_yi=market_cap_yi,
            signal_chg=float(extra.get("signal_chg") or 0),
            signal_close=sc,
            limit_price=pullback_limit_price(cfg, sc),
            flow_sum_10=float(extra.get("flow_sum_10") or 0),
            flow_near5=float(extra.get("flow_near5") or 0),
            flow_prev5=float(extra.get("flow_prev5") or 0),
            flow_to_mcap=float(extra.get("flow_to_mcap") or 0),
            vol_ma_ratio=float(extra.get("vol_ma_ratio") or 0),
            up_days=int(extra.get("up_days") or 0),
            entry_mode=entry_mode,
            entry_hint=entry_hint,
            target_ret=target,
            floor_ret=floor,
            score=0.0,
        )

    if market_cap_yi < float(cfg.get("min_market_cap_yi") or 100):
        return fail("市值未达100亿")
    if cfg.get("exclude_st", True) and "ST" in (name or "").upper():
        return fail("ST")
    if cfg.get("exclude_bj", True) and str(code).startswith(("4", "8")):
        return fail("北交所")

    if len(bars) < w + 1:
        return fail("K线不足")

    i = signal_index if signal_index is not None else len(bars) - 1
    if i < w or i >= len(bars):
        return fail("信号日索引无效")

    sig = bars[i]
    chg = float(sig.get("change_pct") or 0)
    signal_date = str(sig.get("trade_date") or sig.get("date") or "")
    signal_close = _f(sig.get("close"))
    entry_hint = build_entry_hint(cfg, signal_close=signal_close)
    if not is_limit_up(chg, code):
        return fail(
            "非涨停",
            signal_date=signal_date,
            signal_chg=chg,
            signal_close=signal_close,
        )

    pre = bars[i - w : i]
    vols = [float(b.get("volume") or 0) for b in pre]
    if any(v <= 0 for v in vols):
        return fail("前量无效", signal_date=signal_date, signal_chg=chg)

    prev5, near5 = vols[:5], vols[5:]
    ma_prev = sum(prev5) / 5
    ma_near = sum(near5) / 5
    if ma_prev <= 0:
        return fail("前量均值为0", signal_date=signal_date, signal_chg=chg)
    vol_ratio = ma_near / ma_prev
    min_vol = float(cfg.get("min_vol_ma_ratio") or 1.1)
    max_vol = float(cfg.get("max_vol_ma_ratio") or 0)
    if vol_ratio < min_vol:
        return fail(
            f"放量不足({vol_ratio:.2f}<{min_vol})",
            signal_date=signal_date,
            signal_chg=chg,
            vol_ma_ratio=vol_ratio,
        )
    if max_vol > 0 and vol_ratio > max_vol:
        return fail(
            f"放量过大({vol_ratio:.2f}>{max_vol})",
            signal_date=signal_date,
            signal_chg=chg,
            vol_ma_ratio=vol_ratio,
        )

    chain = prev5[-1:] + near5
    up_days = sum(1 for j in range(1, len(chain)) if chain[j] > chain[j - 1])
    if up_days < int(cfg.get("min_up_days_in_5") or 3):
        return fail(
            f"放量天数不足({up_days})",
            signal_date=signal_date,
            signal_chg=chg,
            vol_ma_ratio=vol_ratio,
            up_days=up_days,
        )

    if cfg.get("reject_pulse_fake", True):
        spike = float(cfg.get("pulse_spike") or 3.0)
        for j, v in enumerate(vols):
            if v > spike * ma_prev:
                after = vols[j + 1 : j + 3]
                if after and (sum(after) / len(after)) < 1.1 * ma_prev:
                    return fail(
                        "脉冲假放量",
                        signal_date=signal_date,
                        signal_chg=chg,
                        vol_ma_ratio=vol_ratio,
                        up_days=up_days,
                    )

    flow_vals: list[float] = []
    for b in pre:
        d = str(b.get("trade_date") or b.get("date") or "")
        if d not in flows:
            return fail(
                "主力数据缺失",
                signal_date=signal_date,
                signal_chg=chg,
                vol_ma_ratio=vol_ratio,
                up_days=up_days,
            )
        flow_vals.append(float(flows[d]))

    flow_sum = sum(flow_vals)
    flow_prev5 = sum(flow_vals[:5])
    flow_near5 = sum(flow_vals[5:])
    if cfg.get("require_flow_sum_positive", True) and flow_sum <= 0:
        return fail(
            "10日主力累计≤0",
            signal_date=signal_date,
            signal_chg=chg,
            vol_ma_ratio=vol_ratio,
            up_days=up_days,
            flow_sum_10=flow_sum,
        )

    mcap_yuan = market_cap_yi * 1e8
    flow_to_mcap = (flow_sum / mcap_yuan) if mcap_yuan > 0 else 0.0
    watch_th = float(cfg.get("watch_flow_to_mcap") or 0.005)
    focus_th = float(cfg.get("focus_flow_to_mcap") or 0.008)

    if flow_to_mcap < watch_th:
        return fail(
            f"主力/市值不足({flow_to_mcap:.2%}<{watch_th:.2%})",
            signal_date=signal_date,
            signal_chg=chg,
            vol_ma_ratio=vol_ratio,
            up_days=up_days,
            flow_sum_10=flow_sum,
            flow_near5=flow_near5,
            flow_prev5=flow_prev5,
            flow_to_mcap=flow_to_mcap,
        )

    pool = "watch"
    if flow_to_mcap >= focus_th:
        pool = "focus"
        if cfg.get("focus_require_vol_band"):
            vmin = float(cfg.get("focus_vol_min") or 1.2)
            vmax = float(cfg.get("focus_vol_max") or 1.8)
            if not (vmin <= vol_ratio <= vmax):
                pool = "watch"
        if cfg.get("focus_require_flow_accel") and flow_near5 < flow_prev5:
            pool = "watch"

    # 评分：主力强度为主，放量温和加分
    score = min(100.0, flow_to_mcap / focus_th * 70.0)
    if 1.2 <= vol_ratio <= 1.8:
        score += 15.0
    if flow_near5 >= flow_prev5:
        score += 10.0
    if pool == "focus":
        score += 5.0
    score = round(min(100.0, score), 2)

    close_px = round(signal_close, 4) if signal_close and signal_close > 0 else None
    limit_price = pullback_limit_price(cfg, signal_close)

    return LimitupEval(
        ok=True,
        pool=pool,
        reason="ok",
        code=str(code).zfill(6),
        name=name,
        signal_date=signal_date,
        market_cap_yi=round(market_cap_yi, 2),
        signal_chg=round(chg, 2),
        signal_close=close_px,
        limit_price=limit_price,
        flow_sum_10=round(flow_sum, 2),
        flow_near5=round(flow_near5, 2),
        flow_prev5=round(flow_prev5, 2),
        flow_to_mcap=round(flow_to_mcap, 6),
        vol_ma_ratio=round(vol_ratio, 3),
        up_days=up_days,
        entry_mode=entry_mode,
        entry_hint=entry_hint,
        target_ret=target,
        floor_ret=floor,
        score=score,
    )
