from __future__ import annotations

from typing import Any

from app.apattern import store
from app.apattern.messages import data_message, position_message
from app.apattern.rules import PositionState, apply_trigger, evaluate_month, held_months
from app.apattern.sources import is_a_share


def open_manual(code: str, entry_date: str, price: float, name: str = "", signal_id: int | None = None) -> int:
    code = code.strip()
    if not is_a_share(code):
        raise ValueError("请填写 6 位 A 股代码")
    if price <= 0:
        raise ValueError("成交价要大于 0")
    if len(entry_date) < 7:
        raise ValueError("请填写入场日期")
    stock = store.stock_map().get(code) or {}
    return store.open_position(
        {
            "code": code,
            "name": name or stock.get("name") or code,
            "signal_id": signal_id,
            "entry_date": entry_date[:10],
            "entry_month": entry_date[:7],
            "entry_price": price,
            "theoretical_entry": None,
            "note": "",
        }
    )


def _state(pos: dict[str, Any]) -> PositionState:
    return PositionState(
        entry_price=float(pos["entry_price"]),
        entry_month=str(pos["entry_month"]),
        quality=str(pos["quality"]),
        status=str(pos["status"]),
        add_price=float(pos["add_price"]) if pos.get("add_price") is not None else None,
    )


def mark_month(month: str) -> list[dict[str, Any]]:
    """用某一已收盘月份更新所有未结束持仓。重复执行不会重复提醒。"""
    alerts: list[dict[str, Any]] = []
    for pos in store.list_positions(include_closed=False):
        if held_months(str(pos["entry_month"]), month) < 1:
            continue
        bar = store.month_bar(str(pos["code"]), month)
        if bar is None or not int(bar["is_complete"]):
            title, body = data_message(f"{pos['code']} 缺少 {month} 的已收盘月线，这笔持仓本轮不判断")
            alerts.append(
                {
                    "kind": "data",
                    "title": title,
                    "body": body,
                    "dedupe_key": f"data:{pos['id']}:{month}",
                }
            )
            continue
        state = _state(pos)
        actions = evaluate_month(state, month, float(bar["close"]))
        for action in actions:
            inserted = store.add_position_event(
                int(pos["id"]),
                month,
                action.kind,
                action.close,
                action.threshold,
                action.note,
            )
            if inserted is None:
                continue
            apply_trigger(state, action)
            fields: dict[str, Any] = {"status": state.status}
            if action.kind == "add":
                fields["add_month"] = month
            store.update_position(int(pos["id"]), **fields)
            title, body = position_message(action.kind, pos, action.close, action.threshold, action.note)
            alerts.append(
                {
                    "kind": action.kind,
                    "title": title,
                    "body": body,
                    "dedupe_key": f"{action.kind}:{pos['id']}:{month}",
                }
            )
    return alerts


def fill(position_id: int, action: str, price: float, trade_date: str) -> None:
    pos = store.get_position(position_id)
    if pos is None:
        raise ValueError("找不到这笔持仓")
    day = (trade_date or store.now_iso()[:10])[:10]
    month = day[:7]
    if action == "add":
        if price <= 0:
            raise ValueError("补仓价要大于 0")
        store.update_position(
            position_id,
            add_price=price,
            add_date=day,
            add_month=pos.get("add_month") or month,
            quality="low",
            qty_ratio=1,
            status="open",
        )
        store.add_position_event(position_id, month, "add_filled", price, price, "用户确认已补仓")
        return
    if action == "exit":
        if price <= 0:
            raise ValueError("平仓价要大于 0")
        reason = {"pending_stop": "stop", "pending_exit": "expiry"}.get(str(pos["status"]), "manual")
        store.update_position(
            position_id,
            status="closed",
            exit_price=price,
            exit_date=day,
            exit_reason=reason,
        )
        store.add_position_event(position_id, month, "exit_filled", price, price, reason)
        return
    if action == "dismiss":
        if pos["status"] == "closed":
            return
        store.update_position(position_id, status="open")
        store.add_position_event(position_id, month, "dismissed", None, None, "用户本轮未按提醒执行")
        return
    raise ValueError("未知动作")
