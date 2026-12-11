"""提醒文案。先说结论和该做什么，数字放在后面。"""

from __future__ import annotations

import html

from app.apattern.rules import DISCLAIMER

_BADGES = (
    ("快金叉", "#9a3412", "#fff7ed", "#fdba74"),
    ("先观察", "#b45309", "#fffbeb", "#fde68a"),
    ("先别买", "#1d4ed8", "#eff6ff", "#bfdbfe"),
    ("可以买一半", "#047857", "#ecfdf5", "#a7f3d0"),
    ("可以补仓", "#c2410c", "#fff7ed", "#fed7aa"),
    ("考虑卖出", "#b91c1c", "#fef2f2", "#fecaca"),
    ("到期卖出", "#1e3a8a", "#eff6ff", "#bfdbfe"),
    ("这轮暂停", "#57534e", "#fafaf9", "#e7e5e4"),
    ("测试", "#57534e", "#fafaf9", "#e7e5e4"),
)


def _n(value: object, digits: int = 2) -> str:
    if value is None or value == "":
        return "—"
    try:
        return f"{float(value):.{digits}f}"
    except (TypeError, ValueError):
        return str(value)


def _name(row: dict) -> str:
    name = str(row.get("name") or "").strip()
    code = str(row.get("code") or "").strip()
    if name and code and name != code:
        return f"{name}（{code}）"
    return name or code or "这只股票"


def _money(value: object) -> str:
    text = _n(value)
    return "—" if text == "—" else f"{text} 元"


def letter(title: str, lead: str, action: str, facts: list[tuple[str, str]], extra: str = "") -> tuple[str, str]:
    lines = [lead, "", "你要做的事", action, "", "关键数字"]
    lines.extend(f"{label}：{value}" for label, value in facts)
    if extra:
        lines.extend(["", "补充", extra])
    lines.extend(["", DISCLAIMER])
    return title, "\n".join(lines)


def preview_message(row: dict) -> tuple[str, str]:
    who = _name(row)
    return letter(
        f"先别买：{who}金叉了，还要等开盘价",
        f"{who}的月线已经金叉，而且金叉发生在零轴下面。它便不便宜，要等下个月第一个交易日的开盘价才能确定。",
        "今天先不要下单。如果开盘价仍处在偏低位置，下一封邮件的标题会写成「可以买一半」。",
        [
            ("股票", who),
            ("金叉月份", str(row.get("cross_month") or "—")),
            ("该月收盘", _money(row.get("signal_close"))),
            ("若按收盘价估算的分位", f"{_n(row.get('preview_pct'), 1)}%（只是预估）"),
            ("DIF", _n(row.get("dif"), 2)),
            ("DEA", _n(row.get("dea"), 2)),
        ],
        "分位不超过 50%，才进入右侧选票。开盘价和收盘价可能差一截，所以现在还不能确认。",
    )


def entry_message(row: dict) -> tuple[str, str]:
    who = _name(row)
    when = row.get("entry_date") or "下个月第一个交易日"
    return letter(
        f"可以买一半：{who}",
        f"{who}三个条件都齐了：月线金叉、指标还在零轴下面、价格处在近三年偏低的位置。",
        f"如果决定参与，先买计划金额的大约一半，另一半现金留着。参考买点是 {when} 的开盘价 {_money(row.get('theoretical_entry'))}。成交后，在本机面板填上实际价格。",
        [
            ("股票", who),
            ("金叉月份", str(row.get("cross_month") or "—")),
            ("买入月份", str(row.get("entry_month") or "—")),
            ("开盘参考价", _money(row.get("theoretical_entry"))),
            ("价格分位", f"{_n(row.get('pct_rank'), 1)}%（50% 以内才进入右侧选票）"),
            ("金叉月收盘", _money(row.get("signal_close"))),
            ("DIF", _n(row.get("dif"), 2)),
        ],
        "这不是自动下单。买多少、买不买，由你自己决定。",
    )


def position_message(kind: str, pos: dict, close: float, threshold: float, note: str) -> tuple[str, str]:
    who = _name(pos)
    entry = float(pos.get("entry_price") or 0)
    blended = entry * 0.9625
    stop = entry * 0.9625 * 0.85
    if kind == "add":
        extra = "补上之后，成本大约是入场价的 0.9625 倍。以后只有跌破这条成本往下 15% 的线，才会收到卖出提醒。"
        if "止损" in note:
            extra = "这个月的收盘已经低于补仓之后的止损线。补之前请先想清楚，还要不要把另一半买进去。"
        return letter(
            f"可以补仓：{who}跌到了质量线",
            f"{who}这个月收在了入场价的 92.5% 以下。按规则，它从「拿着等一年」变成「可以补上另一半，用来摊低成本」。",
            f"如果还愿意持有，买入剩下的一半。理论补仓价是 {_money(threshold)}，也就是入场价的 0.925 倍。买完后把实际成交价填进面板。",
            [
                ("股票", who),
                ("当初买入", f"{pos.get('entry_date') or '—'}，{_money(entry)}"),
                ("本月收盘", _money(close)),
                ("补仓参考价", f"{_money(threshold)}（0.925 倍入场价）"),
                ("补完后的大致成本", _money(blended)),
                ("补完后的止损参考", _money(stop)),
            ],
            extra,
        )
    if kind == "stop":
        return letter(
            f"考虑卖出：{who}跌破了止损线",
            f"{who}已经补过仓。这个月收盘跌到了摊薄成本往下 15% 的位置，规则上该离场了。",
            "卖出目前还拿着的全部仓位。卖完后在面板填写实际卖出价。还没补过仓的股票，不会收到这种提醒。",
            [
                ("股票", who),
                ("当初买入价", _money(entry)),
                ("本月收盘", _money(close)),
                ("止损线", f"{_money(threshold)}（0.9625 倍入场价，再乘 0.85）"),
            ],
        )
    return letter(
        f"到期卖出：{who}已经拿满一年",
        f"{who}从买入到现在满 12 个月了。这套规则不设止盈，时间到了就退出。",
        "卖掉还持有的仓位，并在面板记下实际卖出价。",
        [
            ("股票", who),
            ("买入日", str(pos.get("entry_date") or "—")),
            ("买入价", _money(entry)),
            ("本月收盘", _money(close)),
            ("卖出参考", _money(threshold)),
        ],
        "高质仓不会中途止损；低质仓如果更早跌破止损线，你会先收到卖出提醒。",
    )


def _names(rows: list[dict], limit: int = 8) -> str:
    parts = []
    for row in rows[:limit]:
        extras = []
        pct = row.get("pct_rank")
        if pct not in (None, ""):
            extras.append(f"分位 {_n(pct, 1)}%")
        gain = row.get("gain")
        if gain not in (None, ""):
            days = int(row.get("gain_days") or 20)
            extras.append(f"近{days}日 {float(gain) * 100:+.1f}%")
        extra = f"，{'，'.join(extras)}" if extras else ""
        parts.append(f"{_name(row)}{extra}")
    if not parts:
        return "无"
    if len(rows) > len(parts):
        return "；".join(parts) + f"；另有 {len(rows) - len(parts)} 只"
    return "；".join(parts)


PICK_VERSION = "v1"
PICK_GROUPS = ("可以买一半", "纯右侧", "短线右侧", "主力大涨")


def _pick_line(row: dict) -> str | None:
    code = str(row.get("code") or "").strip()
    if len(code) != 6 or not code.isdigit():
        return None
    name = str(row.get("name") or code).replace("|", " ").replace("\r", " ").replace("\n", " ").strip() or code
    return f"{code}|{name}"


def recommendation_text(day: str, month: str, groups: dict[str, list[dict]]) -> str:
    """每日推荐的固定正文。APP 只解析 STOCKAPP_PICKS 与 END_STOCKAPP_PICKS 之间的行。

    前三组固定为「可以买一半」「纯右侧」「短线右侧」，顺序不变。第四组「主力大涨」接在后面。没有票也保留「组名: 0」。
    每只票一行：6 位代码、竖线、名称。同一组按代码排序。
    """
    lines = [
        f"STOCKAPP_PICKS {PICK_VERSION}",
        f"date: {day}",
        f"month: {month}",
    ]
    for group in PICK_GROUPS:
        picked: list[str] = []
        seen: set[str] = set()
        for row in groups.get(group) or []:
            line = _pick_line(row)
            if line is None:
                continue
            code = line.split("|", 1)[0]
            if code in seen:
                continue
            seen.add(code)
            picked.append(line)
        picked.sort()
        lines.append(f"{group}: {len(picked)}")
        lines.extend(picked)
    lines.extend(["END_STOCKAPP_PICKS", "", DISCLAIMER])
    return "\n".join(lines)


def combine_reports(*bodies: str) -> str:
    """把个股、行业 ETF、前夜赛道拼成一封信。各段标记保留，免责声明只留在最后。"""
    chunks: list[str] = []
    for body in bodies:
        text = body.strip()
        if not text:
            continue
        lines = text.splitlines()
        while lines and not lines[-1].strip():
            lines.pop()
        if lines and lines[-1].strip() == DISCLAIMER:
            lines.pop()
        while lines and not lines[-1].strip():
            lines.pop()
        chunks.append("\n".join(lines))
    return "\n\n".join(chunks) + "\n\n" + DISCLAIMER


def daily_report(
    day: str,
    month: str,
    confirmed: list[dict],
    pure: list[dict] | None = None,
    shorts: list[dict] | None = None,
    surges: list[dict] | None = None,
) -> tuple[str, str]:
    body = recommendation_text(
        day,
        month,
        {
            "可以买一半": confirmed,
            "纯右侧": pure or [],
            "短线右侧": shorts or [],
            "主力大涨": surges or [],
        },
    )
    return f"每日推荐 {day}", body


_STATUS = {
    "confirmed": "可以买一半",
    "awaiting_entry": "待开盘确认",
    "rejected_pct": "分位不够，先别买",
    "deduped": "12个月内重复",
    "insufficient": "历史不足",
}


def recent_cross_message(month: str, rows: list[dict]) -> tuple[str, str]:
    lines = []
    for row in rows[:12]:
        state = _STATUS.get(str(row.get("status") or ""), str(row.get("status") or "—"))
        lines.append(f"{_name(row)}，{row.get('cross_month')} 金叉，{state}")
    listed = "；".join(lines) if lines else "无"
    more = f"还有 {len(rows) - len(lines)} 只。" if len(rows) > len(lines) else "以上就是全部。"
    return letter(
        f"近3个月金叉：{len(rows)} 只",
        f"从 {month} 往前数 3 个月，这些股票的月线出现过金叉。总市值低于 50 亿的没有放进来。",
        "「可以买一半」才考虑下单。「待开盘确认」和「分位不够」都先别买。",
        [("统计到", month), ("数量", f"{len(rows)} 只"), ("名单", listed)],
        more,
    )


def near_message(month: str, rows: list[dict]) -> tuple[str, str]:
    lines = []
    for row in rows[:8]:
        gap = None
        if row.get("dea") is not None and row.get("dif") is not None:
            gap = float(row["dea"]) - float(row["dif"])
        lines.append(f"{_name(row)}，分位 {_n(row.get('pct_rank'), 1)}%，还差 {_n(gap, 3)}")
    listed = "；".join(lines) if lines else "名单见本机面板"
    more = f"还有 {len(rows) - min(len(rows), 8)} 只，放在当天汇总邮件里。" if len(rows) > 8 else "完整名单也在当天汇总里。"
    return letter(
        f"即将金叉：{len(rows)} 只股票月线已经抬头",
        f"{month} 这批股票收盘已经高于上个月，价格还离近 12 个月的低点不远，分位也在 50% 以内。DIF 仍在零轴下面，离 DEA 的距离比上个月至少缩短了一半，但还没金叉。",
        "这是提前提醒，不是买入信号。先不要下单。真正可以考虑买的时候，邮件标题会写成「可以买一半」。",
        [("数据月份", month), ("数量", f"{len(rows)} 只"), ("其中几只", listed)],
        more + " 总市值低于 50 亿的没有放进来。",
    )


def data_message(reason: str) -> tuple[str, str]:
    return letter(
        "这轮暂停：行情没核对上，先不发买卖建议",
        "这轮数据没有通过检查。缺少或对不上的行情，不会拿来提醒你买或卖。",
        "先不要根据这封邮件操作。可以打开本机面板看进度，过一会儿再更新一次。",
        [("原因", reason)],
    )


def watch_message(month: str, total: int, top: list[dict]) -> tuple[str, str]:
    if total == 1 and top:
        return _one_watch(month, top[0])
    lines = []
    for row in top[:8]:
        lines.append(f"{_name(row)}，分位 {_n(row.get('pct_rank'), 1)}%，DIF {_n(row.get('dif'), 2)}")
    listed = "；".join(lines) if lines else "名单见本机面板"
    more = f"还有 {total - len(lines)} 只，放在本机面板里。" if total > len(lines) else "完整名单在本机面板。"
    return letter(
        f"先观察：{total} 只股票价格偏低，但还没金叉",
        f"{month} 这批股票价格处在近三年偏低的位置，指标也在零轴下面，只是月线还没有金叉。",
        "当成观察名单即可，不要按这封邮件买入。真正可以考虑买的时候，邮件标题会写成「可以买一半」。",
        [("数据月份", month), ("数量", f"{total} 只"), ("其中几只", listed)],
        more,
    )


def _one_watch(month: str, row: dict) -> tuple[str, str]:
    who = _name(row)
    price_note = "这个月还没走完，价格只是暂用的" if row.get("is_estimate") else "这是该月收盘价"
    dif = _n(row.get("dif"), 2)
    dea = _n(row.get("dea"), 2)
    return letter(
        f"先观察：{who}还没到买点",
        f"{who}现在价格偏低，指标也在零轴下面，但月线还没有金叉。这是观察，不是买入信号。",
        "先放着看，不要因为这封邮件下单。以后如果标题变成「可以买一半」，再决定买不买。",
        [
            ("股票", who),
            ("数据月份", str(row.get("as_of_month") or month)),
            ("价格", f"{_money(row.get('price'))}（{price_note}）"),
            ("便宜程度", f"{_n(row.get('pct_rank'), 1)}%（近 36 个月收盘里，数值越低越便宜，20% 以内才算低）"),
            ("DIF", dif),
            ("DEA", dea),
            ("还差什么", "DIF 还在 DEA 下面，金叉是 DIF 从下往上穿过 DEA"),
        ],
    )


def test_message() -> tuple[str, str]:
    return letter(
        "测试：邮箱已经打通",
        "这封信只是用来确认手机能收到提醒，里面没有买卖建议。",
        "不用做任何操作。以后正式邮件的标题会写成「可以买一半」「先观察」或「考虑卖出」。",
        [("收件邮箱", "你刚才配置的 QQ 邮箱")],
    )


def html_document(cards: list[tuple[str, str]]) -> str:
    text = cards[0][1] if len(cards) == 1 else ""
    markers = ("STOCKAPP_PICKS", "STOCKAPP_ETF", "STOCKAPP_EARLY", "STOCKAPP_VALUE")
    machine = bool(text) and any(token in text for token in markers)
    if machine:
        body = _picks_html(text)
    else:
        body = "".join(_card_html(title, card) for title, card in cards)
    width = "1080px" if machine and any(token in text for token in markers[1:]) else "560px"
    return (
        "<!DOCTYPE html><html><body style=\"margin:0;padding:0;background:#f5f5f4;\">"
        f"<div style=\"max-width:{width};margin:0 auto;padding:20px 14px 28px;"
        "font-family:-apple-system,'PingFang SC','Hiragino Sans GB','Microsoft YaHei',sans-serif;"
        "color:#1c1917;\">"
        f"{body}"
        "<p style=\"margin:18px 4px 0;font-size:12px;line-height:1.6;color:#a8a29e;\">"
        f"{html.escape(DISCLAIMER)} 本机面板 http://127.0.0.1:8790/</p>"
        "</div></body></html>"
    )


def _picks_html(text: str) -> str:
    return (
        "<pre style=\"margin:0;padding:16px;white-space:pre-wrap;"
        "font-family:ui-monospace,SFMono-Regular,Menlo,Consolas,monospace;"
        "font-size:14px;line-height:1.55;color:#1c1917;\">"
        f"{html.escape(text)}</pre>"
    )


def _badge(title: str) -> tuple[str, str, str, str]:
    for name, ink, bg, border in _BADGES:
        if title.startswith(name):
            return name, ink, bg, border
    return "提醒", "#1c1917", "#ffffff", "#e7e5e4"


def _card_html(title: str, text: str) -> str:
    badge, ink, bg, border = _badge(title)
    headline = title.split("：", 1)[1].strip() if "：" in title else title
    lead, action, facts, extra = _parts(text)
    fact_rows = "".join(
        "<tr>"
        f"<td style=\"padding:7px 0;color:#78716c;font-size:14px;vertical-align:top;width:108px;\">{html.escape(label)}</td>"
        f"<td style=\"padding:7px 0;font-size:15px;font-weight:600;vertical-align:top;\">{html.escape(value)}</td>"
        "</tr>"
        for label, value in facts
    )
    extra_html = ""
    if extra:
        extra_html = (
            "<p style=\"margin:14px 0 0;font-size:14px;line-height:1.65;color:#57534e;\">"
            f"{html.escape(extra)}</p>"
        )
    return (
        "<div style=\"background:#ffffff;border:1px solid #e7e5e4;border-radius:16px;"
        "padding:18px 18px 16px;margin:0 0 14px;\">"
        f"<div style=\"display:inline-block;background:{bg};color:{ink};border:1px solid {border};"
        "border-radius:999px;padding:3px 10px;font-size:13px;font-weight:700;\">"
        f"{html.escape(badge)}</div>"
        "<h1 style=\"margin:10px 0 0;font-size:22px;line-height:1.35;font-weight:700;\">"
        f"{html.escape(headline)}</h1>"
        "<p style=\"margin:12px 0 0;font-size:16px;line-height:1.7;\">"
        f"{html.escape(lead)}</p>"
        "<div style=\"margin-top:14px;background:#fafaf9;border-radius:12px;padding:12px 14px;\">"
        "<div style=\"font-size:12px;color:#78716c;\">你要做的事</div>"
        "<div style=\"margin-top:4px;font-size:16px;line-height:1.65;font-weight:600;\">"
        f"{html.escape(action)}</div></div>"
        "<table style=\"width:100%;border-collapse:collapse;margin-top:8px;\">"
        f"{fact_rows}</table>"
        f"{extra_html}</div>"
    )


def _parts(text: str) -> tuple[str, str, list[tuple[str, str]], str]:
    section = "lead"
    buckets: dict[str, list[str]] = {"lead": [], "action": [], "facts": [], "extra": []}
    for raw in text.splitlines():
        line = raw.strip()
        if line == DISCLAIMER or not line:
            continue
        if line == "你要做的事":
            section = "action"
            continue
        if line == "关键数字":
            section = "facts"
            continue
        if line == "补充":
            section = "extra"
            continue
        buckets[section].append(line)
    facts: list[tuple[str, str]] = []
    for line in buckets["facts"]:
        if "：" in line:
            label, value = line.split("：", 1)
            facts.append((label, value))
        else:
            facts.append(("说明", line))
    return (
        "".join(buckets["lead"]),
        "".join(buckets["action"]),
        facts,
        "".join(buckets["extra"]),
    )
