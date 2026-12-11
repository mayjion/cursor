"""把提醒送到已配置的免费渠道。没配渠道时只留在本机面板。"""

from __future__ import annotations

import base64
import hashlib
import hmac
import json
import logging
import smtplib
import time
import urllib.parse
from email.message import EmailMessage

import httpx

from app.apattern import store
from app.apattern.calendar_util import quiet_until
from app.apattern.config import notify_channels, quiet_hours
from app.apattern.messages import html_document

log = logging.getLogger("apattern")


def mail_subject(body: str) -> str:
    return "每日推荐"


def _email(cfg: dict, title: str, body: str, cards: list[tuple[str, str]] | None = None) -> str:
    message = EmailMessage()
    message["Subject"] = mail_subject(body)
    message["From"] = cfg["mail_from"]
    message["To"] = cfg["to"]
    message.set_content(body)
    message.add_alternative(html_document(cards or [(title, body)]), subtype="html")
    if cfg.get("ssl", True):
        with smtplib.SMTP_SSL(cfg["host"], int(cfg["port"]), timeout=30) as smtp:
            smtp.login(cfg["username"], cfg["password"])
            smtp.send_message(message)
    else:
        with smtplib.SMTP(cfg["host"], int(cfg["port"]), timeout=30) as smtp:
            smtp.starttls()
            smtp.login(cfg["username"], cfg["password"])
            smtp.send_message(message)
    return "ok"


def _pushplus(cfg: dict, title: str, body: str) -> str:
    resp = httpx.post(
        "https://www.pushplus.plus/send",
        json={"token": cfg["token"], "title": title[:100], "content": body, "template": "txt"},
        timeout=20,
    )
    resp.raise_for_status()
    data = resp.json()
    if str(data.get("code")) not in {"200", "0"}:
        raise RuntimeError(str(data.get("msg") or data)[:200])
    return "ok"


def _serverchan(cfg: dict, title: str, body: str) -> str:
    resp = httpx.post(
        f"https://sctapi.ftqq.com/{cfg['sendkey']}.send",
        data={"title": title[:32], "desp": body},
        timeout=20,
    )
    resp.raise_for_status()
    data = resp.json()
    if data.get("code") not in (0, "0", None) and data.get("data") is None:
        raise RuntimeError(str(data)[:200])
    return "ok"


def _wecom(cfg: dict, title: str, body: str) -> str:
    text = f"{title}\n{body}"
    if len(text) > 2000:
        text = text[:2000] + "…"
    resp = httpx.post(cfg["webhook"], json={"msgtype": "text", "text": {"content": text}}, timeout=20)
    resp.raise_for_status()
    data = resp.json()
    if int(data.get("errcode") or 0) != 0:
        raise RuntimeError(str(data)[:200])
    return "ok"


def _dingtalk(cfg: dict, title: str, body: str) -> str:
    url = cfg["webhook"]
    secret = cfg.get("secret") or ""
    if secret:
        stamp = str(int(time.time() * 1000))
        raw = f"{stamp}\n{secret}".encode()
        sign = urllib.parse.quote_plus(base64.b64encode(hmac.new(secret.encode(), raw, hashlib.sha256).digest()))
        join = "&" if "?" in url else "?"
        url = f"{url}{join}timestamp={stamp}&sign={sign}"
    text = f"{title}\n{body}"
    if len(text) > 2000:
        text = text[:2000] + "…"
    resp = httpx.post(url, json={"msgtype": "text", "text": {"content": text}}, timeout=20)
    resp.raise_for_status()
    data = resp.json()
    if int(data.get("errcode") or 0) != 0:
        raise RuntimeError(str(data)[:200])
    return "ok"


def _ntfy(cfg: dict, title: str, body: str) -> str:
    url = f"{cfg['server']}/{cfg['topic']}"
    resp = httpx.post(
        url,
        content=body.encode("utf-8"),
        headers={"Title": title[:200], "Content-Type": "text/plain; charset=utf-8"},
        timeout=20,
    )
    resp.raise_for_status()
    return "ok"


_SENDERS = {
    "email": _email,
    "pushplus": _pushplus,
    "serverchan": _serverchan,
    "wecom": _wecom,
    "dingtalk": _dingtalk,
    "ntfy": _ntfy,
}


def send_all(
    title: str,
    body: str,
    cards: list[tuple[str, str]] | None = None,
    only: tuple[str, ...] | None = None,
) -> dict[str, str]:
    channels = notify_channels()
    if only is not None:
        channels = {name: cfg for name, cfg in channels.items() if name in only}
    if not channels:
        return {"local": "ok"}
    results: dict[str, str] = {}
    for name, cfg in channels.items():
        try:
            if name == "email":
                results[name] = _email(cfg, title, body, cards)
            else:
                results[name] = _SENDERS[name](cfg, title, body)
        except Exception as exc:  # noqa: BLE001
            log.warning("推送失败 %s：%s", name, exc)
            results[name] = f"error: {exc}"[:300]
    return results


def _batch_text(rows: list[dict]) -> tuple[str, str]:
    if len(rows) == 1:
        return str(rows[0]["title"]), str(rows[0]["body"])
    title = f"A形态提醒 {len(rows)} 条"
    body = "\n\n".join(str(row["body"]) for row in rows)
    if len(body) > 3500:
        body = body[:3500] + "\n…其余内容见本机面板 http://127.0.0.1:8790/"
    return title, body


def _deliver(rows: list[dict]) -> dict[str, str]:
    if not rows:
        return {}
    email_only = {"etf": "每日推荐", "early": "每日推荐", "bundle": "每日推荐"}
    special = [row for row in rows if str(row.get("kind") or "") in email_only]
    other_rows = [row for row in rows if str(row.get("kind") or "") not in email_only]
    results: dict[str, str] = {}
    if other_rows:
        results.update(_deliver_batch(other_rows, only=None))
    for row in special:
        sent = _deliver_batch([row], only=("email",))
        results.update(sent)
        if sent.get("email") == "ok" or sent.get("local") == "ok":
            continue
        kind = str(row.get("kind") or "")
        log.warning("%s邮件未发出 %s", email_only.get(kind, "报告"), sent)
        store.mark_unsent([int(row["id"])])
    return results


def _deliver_batch(rows: list[dict], only: tuple[str, ...] | None) -> dict[str, str]:
    title, body = _batch_text(rows)
    cards = [(str(row["title"]), str(row["body"])) for row in rows]
    results = send_all(title, body, cards, only=only)
    store.mark_sent([int(row["id"]) for row in rows], json.dumps(results, ensure_ascii=False))
    return results


def push(items: list[dict], *, immediate: bool = False) -> dict[str, object]:
    until = None if immediate else quiet_until(None, quiet_hours())
    deliver_after = until.strftime("%Y-%m-%d %H:%M:%S") if until else None
    ids: list[int] = []
    for item in items:
        nid = store.add_notification(
            str(item["kind"]),
            str(item["title"]),
            str(item["body"]),
            str(item["dedupe_key"]),
            deliver_after,
        )
        if nid:
            ids.append(nid)
    if not ids or until is not None:
        return {"stored": len(ids), "deferred": deliver_after}
    rows = [row for row in store.list_unsent(store.now_iso()) if int(row["id"]) in ids]
    return {"stored": len(ids), "result": _deliver(rows)}


def flush() -> dict[str, object]:
    if quiet_until(None, quiet_hours()) is not None:
        return {"deferred": True}
    rows = store.list_unsent(store.now_iso())
    if not rows:
        return {"sent": 0}
    _deliver(rows)
    return {"sent": len(rows)}
