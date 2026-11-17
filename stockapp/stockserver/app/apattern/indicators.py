"""与需求文档一致的 MACD 和 36 月分位。min_periods 不可改。"""

from __future__ import annotations

import math

import pandas as pd

from app.apattern.rules import MACD_FAST, MACD_SIGNAL, MACD_SLOW, PCT_MAX, PCT_WINDOW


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
