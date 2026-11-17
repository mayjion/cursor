from __future__ import annotations

import os
from functools import lru_cache
from pathlib import Path
from typing import Any

import yaml

ROOT = Path(__file__).resolve().parents[2]
CONFIG_PATH = ROOT / "config" / "apattern.yaml"
ENV_PATH = ROOT / ".env.apattern"


def load_env_file() -> None:
    """把 .env.apattern 写入环境变量，不覆盖已经存在的值。"""
    if not ENV_PATH.exists():
        return
    for raw in ENV_PATH.read_text(encoding="utf-8").splitlines():
        line = raw.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, value = line.split("=", 1)
        key = key.strip()
        value = value.strip().strip('"').strip("'")
        if key:
            os.environ.setdefault(key, value)


load_env_file()


@lru_cache
def load_config() -> dict[str, Any]:
    with CONFIG_PATH.open("r", encoding="utf-8") as handle:
        data = yaml.safe_load(handle) or {}
    if not isinstance(data, dict):
        raise ValueError(f"配置根节点必须是映射：{CONFIG_PATH}")
    return data


def cfg() -> dict[str, Any]:
    return load_config()


def resolve_path(value: str) -> Path:
    path = Path(value)
    if not path.is_absolute():
        path = ROOT / path
    return path


def db_path() -> Path:
    override = os.environ.get("APATTERN_DB", "").strip()
    if override:
        return Path(override)
    data = cfg().get("data") or {}
    return resolve_path(str(data.get("db_path") or "data/apattern.db"))


def data_cfg() -> dict[str, Any]:
    data = dict(cfg().get("data") or {})
    source = os.environ.get("APATTERN_SOURCE", "").strip()
    if source:
        data["source"] = source
    return data


def server_bind() -> tuple[str, int]:
    server = cfg().get("server") or {}
    host = str(server.get("host") or "127.0.0.1")
    port = int(server.get("port") or 8790)
    if host not in {"127.0.0.1", "localhost"} and os.environ.get("APATTERN_ALLOW_LAN") != "1":
        host = "127.0.0.1"
    return host, port


def quiet_hours() -> str:
    notify = cfg().get("notify") or {}
    schedule = cfg().get("schedule") or {}
    return str(notify.get("quiet_hours") or schedule.get("quiet_hours") or "")


def _secret(env_name: str, yaml_value: Any) -> str:
    env_val = os.environ.get(env_name, "").strip()
    if env_val:
        return env_val
    return str(yaml_value or "").strip()


def _turned_on(section: dict[str, Any], env_name: str, secret: str) -> bool:
    if not secret:
        return False
    if os.environ.get(env_name, "").strip():
        return True
    return bool(section.get("enabled"))


def notify_channels() -> dict[str, dict[str, Any]]:
    """返回已启用渠道的明文配置。密钥只在发送时使用。"""
    notify = cfg().get("notify") or {}
    email = dict(notify.get("email") or {})
    email_user = _secret("APATTERN_EMAIL_USER", email.get("username"))
    email_password = _secret("APATTERN_EMAIL_PASSWORD", email.get("password"))
    email_to = _secret("APATTERN_EMAIL_TO", email.get("to"))
    email_from = _secret("APATTERN_EMAIL_FROM", email.get("mail_from")) or email_user
    smtp_host = os.environ.get("APATTERN_SMTP_HOST", "").strip() or str(email.get("smtp_host") or "smtp.qq.com")
    smtp_port = int(os.environ.get("APATTERN_SMTP_PORT", "").strip() or email.get("smtp_port") or 465)

    pushplus = dict(notify.get("pushplus") or {})
    serverchan = dict(notify.get("serverchan") or {})
    wecom = dict(notify.get("wecom") or {})
    dingtalk = dict(notify.get("dingtalk") or {})
    ntfy = dict(notify.get("ntfy") or {})

    channels: dict[str, dict[str, Any]] = {}
    if _turned_on(email, "APATTERN_EMAIL_USER", email_user) and email_password and email_to:
        channels["email"] = {
            "host": smtp_host,
            "port": smtp_port,
            "ssl": bool(email.get("ssl", True)),
            "username": email_user,
            "password": email_password,
            "mail_from": email_from,
            "to": email_to,
        }
    token = _secret("APATTERN_PUSHPLUS_TOKEN", pushplus.get("token"))
    if _turned_on(pushplus, "APATTERN_PUSHPLUS_TOKEN", token):
        channels["pushplus"] = {"token": token}
    sendkey = _secret("APATTERN_SERVERCHAN_KEY", serverchan.get("sendkey"))
    if _turned_on(serverchan, "APATTERN_SERVERCHAN_KEY", sendkey):
        channels["serverchan"] = {"sendkey": sendkey}
    webhook = _secret("APATTERN_WECOM_WEBHOOK", wecom.get("webhook"))
    if _turned_on(wecom, "APATTERN_WECOM_WEBHOOK", webhook):
        channels["wecom"] = {"webhook": webhook}
    ding_webhook = _secret("APATTERN_DINGTALK_WEBHOOK", dingtalk.get("webhook"))
    if _turned_on(dingtalk, "APATTERN_DINGTALK_WEBHOOK", ding_webhook):
        channels["dingtalk"] = {
            "webhook": ding_webhook,
            "secret": _secret("APATTERN_DINGTALK_SECRET", dingtalk.get("secret")),
        }
    topic = _secret("APATTERN_NTFY_TOPIC", ntfy.get("topic"))
    if _turned_on(ntfy, "APATTERN_NTFY_TOPIC", topic):
        server = os.environ.get("APATTERN_NTFY_SERVER", "").strip() or str(ntfy.get("server") or "https://ntfy.sh")
        channels["ntfy"] = {"server": server.rstrip("/"), "topic": topic}
    return channels


def channel_status() -> list[dict[str, str]]:
    labels = [
        ("email", "邮件"),
        ("pushplus", "PushPlus 微信"),
        ("serverchan", "Server酱微信"),
        ("wecom", "企业微信"),
        ("dingtalk", "钉钉"),
        ("ntfy", "ntfy"),
    ]
    enabled = notify_channels()
    return [{"id": key, "label": label, "on": "yes" if key in enabled else "no"} for key, label in labels]
