"""与需求文档一致的 MACD 和 36 月分位。min_periods 不可改。"""

from __future__ import annotations

import math

import pandas as pd

from app.apattern.rules import (
    MACD_FAST,
    MACD_SIGNAL,
    MACD_SLOW,
    MAX_LIFT,
    PCT_MAX,
    PCT_WINDOW,
    PURE_MA_FAST,
    PURE_MA_MID,
    PURE_MA_SLOW,
    PURE_MA_TREND,
    PURE_MAX_EXT,
    PURE_MAX_RET20,
    PURE_MIN_BARS,
    PURE_MIN_RET20,
    PURE_MIN_RET60,
    RIGHT_PCT_MAX,
    SHORT_MAX_EXT,
    SURGE_MIN_CHG,
    SURGE_MIN_FLOW_RATIO,
    SURGE_MIN_FLOW_TO_CAP,
    SHORT_MIN_BARS,
    SHORT_MIN_RET5,
    SHORT_VOL_RATIO,
)


def macd_frame(months: list[str], closes: list[float]) -> pd.DataFrame:
    series = pd.Series(closes, dtype="float64")
    ema_fast = series.ewm(span=MACD_FAST, adjust=False, min_periods=MACD_FAST).mean()
    ema_slow = series.ewm(span=MACD_SLOW, adjust=False, min_periods=MACD_SLOW).mean()
    dif = ema_fast - ema_slow
    dea = dif.ewm(span=MACD_SIGNAL, adjust=False, min_periods=MACD_SIGNAL).mean()
    return pd.DataFrame({"month": list(months), "close": series, "dif": dif, "dea": dea})


def is_golden_cross(dif_prev: float, dea_prev: float, dif: float, dea: float) -> bool:
    """上期 DIF≤DEA，本期 DIF>DEA，且金叉月 DIF≤0。"""
    if not all(math.isfinite(value) for value in (dif_prev, dea_prev, dif, dea)):
        return False
    return dif_prev <= dea_prev and dif > dea and dif <= 0


def is_approaching_cross(dif_prev: float, dea_prev: float, dif: float, dea: float) -> bool:
    """还没金叉，但 DIF 在零轴下，并且本月离 DEA 的距离比上月至少缩短一半。"""
    if not all(math.isfinite(value) for value in (dif_prev, dea_prev, dif, dea)):
        return False
    if dif > 0 or dif > dea:
        return False
    gap = dea - dif
    prev_gap = dea_prev - dif_prev
    if gap <= 0 or prev_gap <= 0:
        return False
    return gap < prev_gap and gap <= prev_gap * 0.5


def is_right_side_bounce(close: float, prev_close: float, recent_closes: list[float]) -> bool:
    """月线收盘高于上一根，并且相对这段月线的最低收盘，涨幅不超过 20%。"""
    if not recent_closes:
        return False
    values = [close, prev_close, *[float(item) for item in recent_closes]]
    if not all(math.isfinite(value) and value > 0 for value in values):
        return False
    if close <= prev_close:
        return False
    trough = min(values[2:])
    return close / trough - 1.0 <= MAX_LIFT + 1e-9


def percentile(price: float, prior_closes: list[float] | object) -> float | None:
    """价格在之前 36 根月收盘中的百分位：小于等于该价格的比例 × 100。越低越便宜。"""
    values = [float(item) for item in list(prior_closes)]  # type: ignore[arg-type]
    if len(values) != PCT_WINDOW or not math.isfinite(price):
        return None
    if any(not math.isfinite(item) or item <= 0 for item in values):
        return None
    return sum(item <= price for item in values) / PCT_WINDOW * 100.0


def passes_percentile(pct: float | None) -> bool:
    return pct is not None and pct <= PCT_MAX + 1e-8


def passes_right_percentile(pct: float | None) -> bool:
    """右侧选票用的分位上限。观察名单仍用更低的 PCT_MAX。"""
    return pct is not None and pct <= RIGHT_PCT_MAX + 1e-8


def _avg(values: list[float]) -> float:
    return sum(values) / len(values)


def _positive(values: list[float]) -> bool:
    return all(math.isfinite(item) and item > 0 for item in values)


def is_pure_right_trend(closes: list[float]) -> bool:
    """日线纯右侧：5/10/20/60 日线向上，收盘在 60 日线上，离 20 日线不超过 5%。"""
    if len(closes) < PURE_MIN_BARS or not _positive(closes[-PURE_MIN_BARS:]):
        return False
    close = closes[-1]
    ma_fast = _avg(closes[-PURE_MA_FAST:])
    ma_mid = _avg(closes[-PURE_MA_MID:])
    ma_slow = _avg(closes[-PURE_MA_SLOW:])
    ma_trend = _avg(closes[-PURE_MA_TREND:])
    ma_mid_prev = _avg(closes[-PURE_MA_MID - 5 : -5])
    ma_slow_prev = _avg(closes[-PURE_MA_SLOW - 5 : -5])
    ma_trend_prev = _avg(closes[-PURE_MA_TREND - 5 : -5])
    if not (ma_fast > ma_mid > ma_slow and close > ma_slow and close > ma_trend):
        return False
    if not (ma_mid > ma_mid_prev and ma_slow > ma_slow_prev and ma_trend > ma_trend_prev):
        return False
    ret20 = close / closes[-21] - 1.0
    ret60 = close / closes[-61] - 1.0
    extension = close / ma_slow - 1.0
    broke = max(closes[-5:]) > max(closes[-25:-5])
    return (
        broke
        and PURE_MIN_RET20 - 1e-12 <= ret20 <= PURE_MAX_RET20 + 1e-12
        and ret60 >= PURE_MIN_RET60 - 1e-12
        and extension <= PURE_MAX_EXT + 1e-12
    )


def is_main_force_surge(change: float, flow_ratio: float, flow_to_cap: float) -> bool:
    """当日涨幅大，并且主力净流入相对成交额和总市值都明显。"""
    if not all(math.isfinite(value) for value in (change, flow_ratio, flow_to_cap)):
        return False
    return (
        change >= SURGE_MIN_CHG - 1e-12
        and flow_ratio >= SURGE_MIN_FLOW_RATIO - 1e-12
        and flow_to_cap >= SURGE_MIN_FLOW_TO_CAP - 1e-12
    )


def is_short_right_trend(closes: list[float], volumes: list[float]) -> bool:
    """短线右侧：收盘站上仍在上抬的 5 日、10 日线，近 5 日放量突破前高。"""
    if len(closes) < SHORT_MIN_BARS or len(volumes) < SHORT_MIN_BARS:
        return False
    if not _positive(closes[-SHORT_MIN_BARS:]):
        return False
    vols = [float(item) for item in volumes[-SHORT_MIN_BARS:]]
    if any(not math.isfinite(item) or item < 0 for item in vols):
        return False
    close = closes[-1]
    ma_fast = _avg(closes[-PURE_MA_FAST:])
    ma_mid = _avg(closes[-PURE_MA_MID:])
    ma_slow = _avg(closes[-PURE_MA_SLOW:])
    ma_mid_prev = _avg(closes[-PURE_MA_MID - 5 : -5])
    if not (close > ma_fast > ma_mid > 0 and ma_mid > ma_mid_prev and close > ma_slow):
        return False
    recent_volume = _avg(vols[-5:])
    base_volume = _avg(vols[-PURE_MA_SLOW:])
    if base_volume <= 0 or recent_volume < base_volume * SHORT_VOL_RATIO:
        return False
    ret5 = close / closes[-6] - 1.0
    extension = close / ma_slow - 1.0
    broke = max(closes[-5:]) > max(closes[-25:-5])
    return broke and ret5 >= SHORT_MIN_RET5 - 1e-12 and extension <= SHORT_MAX_EXT + 1e-12
