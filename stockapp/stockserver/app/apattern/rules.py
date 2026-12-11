"""A 形态交易状态机。数值与需求文档一致，回测引擎不在本仓库时以该文档为准。"""

from __future__ import annotations

from dataclasses import dataclass

PARAM_VERSION = "a-pattern-v2"

# 月线 MACD(12, 26, 9)，EMA adjust=False 且 min_periods 等于 span。
MACD_FAST = 12
MACD_SLOW = 26
MACD_SIGNAL = 9
PCT_WINDOW = 36
PCT_MAX = 20.0
RIGHT_PCT_MAX = 50.0
ADD_MULT = 0.925
BLEND_MULT = 0.9625  # (1 + 0.925) / 2
STOP_MULT = 0.85
HOLD_MONTHS = 12
DEDUPE_MONTHS = 12
RECENT_CROSS_MONTHS = 3
MIN_MARKET_CAP_YI = 50.0
# 右侧、底部刚抬头：当月收盘高于上月，且离近 12 个月最低收盘的涨幅不超过 20%。
LIFT_MONTHS = 12
MAX_LIFT = 0.20

# 日线纯右侧：短中长均线都向上，收盘站在 60 日线上，但还贴着 20 日线。
PURE_MA_FAST = 5
PURE_MA_MID = 10
PURE_MA_SLOW = 20
PURE_MA_TREND = 60
PURE_MIN_BARS = 65
PURE_MIN_RET20 = 0.03
PURE_MAX_RET20 = 0.15
PURE_MIN_RET60 = 0.10
PURE_MAX_EXT = 0.05

# 日线短线右侧：收盘站上 5 日线，近 5 日放量突破前 20 日高点。20 日线可以还没拐头。
SHORT_MIN_BARS = 25
SHORT_MIN_RET5 = 0.06
SHORT_MAX_EXT = 0.25
SHORT_VOL_RATIO = 1.2

# 主力大涨：当日涨幅至少 7%，超大单净流入占成交额至少 20%，并且达到总市值的 1%。
SURGE_MIN_CHG = 0.07
SURGE_MIN_FLOW_RATIO = 0.20
SURGE_MIN_FLOW_TO_CAP = 0.01

# 到期月只平仓，不再在同一根月 K 上补仓。需求写的是持有满 12 个月月末收盘退出。
DISCLAIMER = "仅供个人研究，不构成投资建议，不会自动下单。"


def add_price(entry: float) -> float:
    return entry * ADD_MULT


def stop_price(entry: float) -> float:
    """低质止损线：0.9625 × 实际入场价 P × 0.85。"""
    return entry * BLEND_MULT * STOP_MULT


def blended_cost(entry: float, add_fill: float | None = None) -> float:
    if add_fill is None:
        return entry * BLEND_MULT
    return (entry + add_fill) / 2.0


def leq(left: float, right: float) -> bool:
    return left <= right + 1e-8


@dataclass
class PositionState:
    entry_price: float
    entry_month: str
    quality: str = "high"  # high | low
    status: str = "open"  # open | pending_add | pending_stop | pending_exit | closed
    add_price: float | None = None

    @property
    def qty_ratio(self) -> float:
        return 1.0 if self.quality == "low" or self.add_price is not None else 0.5


@dataclass
class Action:
    kind: str  # add | stop | expiry
    month: str
    close: float
    threshold: float
    note: str


def months_apart(start: str, end: str) -> int:
    sy, sm = (int(part) for part in start.split("-"))
    ey, em = (int(part) for part in end.split("-"))
    return (ey - sy) * 12 + (em - sm)


def recent_months(end: str, count: int = RECENT_CROSS_MONTHS) -> list[str]:
    """含 end 在内、向前数 count 个自然月，按时间从早到晚。"""
    return [add_months(end, -offset) for offset in range(count - 1, -1, -1)]


def cap_is_small(cap_yi: float | None) -> bool:
    """总市值未知不算小盘；只有明确小于 50 亿才不推送。"""
    if cap_yi is None:
        return False
    return float(cap_yi) < MIN_MARKET_CAP_YI


def add_months(month: str, offset: int) -> str:
    year, mon = (int(part) for part in month.split("-"))
    index = year * 12 + (mon - 1) + offset
    new_year, new_mon = divmod(index, 12)
    return f"{new_year:04d}-{new_mon + 1:02d}"


def held_months(entry_month: str, month: str) -> int:
    return months_apart(entry_month, month) + 1


def evaluate_month(state: PositionState, month: str, close: float) -> list[Action]:
    """对一笔已确认持仓，判断这一根已收盘月线要不要提醒。

    补仓成交确认之前，质量仍视为高质，避免用户还没买就按低质止损。
    止损线始终用 0.9625×入场价×0.85，与需求公式一致；实际补仓价只影响盈亏，不改这条线。
    """
    if state.status in {"closed", "pending_stop", "pending_exit"}:
        return []
    held = held_months(state.entry_month, month)
    if held < 1 or held > HOLD_MONTHS:
        return []

    line = stop_price(state.entry_price)
    if held == HOLD_MONTHS:
        if state.quality == "low" and leq(close, line):
            return [Action("stop", month, close, line, "到期月收盘跌破成本-15%止损线，按止损退出")]
        return [Action("expiry", month, close, close, "持有满12个月，按本月收盘平仓")]

    if state.status == "pending_add":
        return []

    if state.quality == "high" and leq(close, add_price(state.entry_price)):
        note = "月收盘≤0.925×入场价，降为低质，补仓剩余50%"
        if leq(close, line):
            note += "。本月收盘已低于理论止损线，补仓前请先人工决定是否还要买"
        return [Action("add", month, close, add_price(state.entry_price), note)]

    if state.quality == "low" and leq(close, line):
        return [Action("stop", month, close, line, "低质持仓月收盘≤0.9625P×0.85，止损")]
    return []


def apply_trigger(state: PositionState, action: Action) -> None:
    if action.kind == "add":
        state.status = "pending_add"
    elif action.kind == "stop":
        state.status = "pending_stop"
    elif action.kind == "expiry":
        state.status = "pending_exit"


def confirm_add(state: PositionState, fill: float) -> None:
    state.add_price = fill
    state.quality = "low"
    state.status = "open"


def paper_fill_add(state: PositionState) -> None:
    """复盘时假定按理论价 0.925P 成交。"""
    confirm_add(state, add_price(state.entry_price))


def position_return(entry: float, exit_price: float, added: bool, add_fill: float | None = None) -> float:
    """投入资金收益率。高质半仓的收益率等于价格涨跌；低质按实际或理论摊薄成本。"""
    if not added:
        return exit_price / entry - 1.0
    cost = blended_cost(entry, add_fill if add_fill is not None else add_price(entry))
    return exit_price / cost - 1.0


def account_return(entry: float, exit_price: float, added: bool, add_fill: float | None = None) -> float:
    """把预留现金按 0 收益计入。高质只有一半资金在场内。"""
    if not added:
        return 0.5 * (exit_price / entry - 1.0)
    return position_return(entry, exit_price, True, add_fill)


def replay(bars: list[tuple[str, float]], entry_month: str, entry_price: float) -> dict[str, object]:
    """按规则自动补仓，复算一笔信号直到退出或数据不够。"""
    state = PositionState(entry_price=entry_price, entry_month=entry_month)
    added = False
    for month, close in bars:
        if months_apart(entry_month, month) < 0:
            continue
        actions = evaluate_month(state, month, close)
        if not actions:
            continue
        action = actions[0]
        if action.kind == "add":
            paper_fill_add(state)
            added = True
            follow = evaluate_month(state, month, close)
            if follow and follow[0].kind == "stop":
                return _replay_exit(state, follow[0], added)
            continue
        return _replay_exit(state, action, added)
    return {
        "status": "holding",
        "quality": state.quality,
        "added": added,
        "exit_month": None,
        "exit_price": None,
        "reason": None,
        "position_return": None,
        "account_return": None,
    }


def _replay_exit(state: PositionState, action: Action, added: bool) -> dict[str, object]:
    exit_price = action.close
    add_fill = state.add_price if added else None
    return {
        "status": "closed",
        "quality": "low" if added else "high",
        "added": added,
        "exit_month": action.month,
        "exit_price": exit_price,
        "reason": action.kind,
        "position_return": position_return(state.entry_price, exit_price, added, add_fill),
        "account_return": account_return(state.entry_price, exit_price, added, add_fill),
    }
