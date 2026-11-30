"""Порт tgcloud/lib/utils.js + общие хелперы (время, HTML-экранирование)."""
from __future__ import annotations

import html
import re
from datetime import datetime, timedelta, timezone
from zoneinfo import ZoneInfo

UNITS = {
    "s": 1, "m": 60, "h": 3600, "d": 86400, "w": 604800, "y": 31536000,
    "с": 1, "м": 60, "ч": 3600, "д": 86400, "н": 604800, "г": 31536000,
}

TIME_TOKEN = re.compile(r"^(?:\d+[smhdwyсмчднг])+$", re.IGNORECASE)
TIME_PARSE = re.compile(r"(\d+)([smhdwyсмчднг])", re.IGNORECASE)

# Защита от переполнения BIGINT/datetime при вводе вроде 99999999999y
MAX_SECONDS = 10**11

_tz: ZoneInfo | timezone = timezone.utc


def set_timezone(name: str) -> None:
    global _tz
    _tz = ZoneInfo(name) if name.upper() != "UTC" else timezone.utc


def now_utc() -> datetime:
    return datetime.now(timezone.utc)


def esc(value: object) -> str:
    """Экранирование пользовательского текста для parse_mode=HTML."""
    return html.escape(str(value), quote=False)


def fmt_dt(dt: datetime | None) -> str:
    """ДД.ММ.ГГГГ ЧЧ:ММ в настроенном часовом поясе."""
    if dt is None:
        return "-"
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=timezone.utc)
    return dt.astimezone(_tz).strftime("%d.%m.%Y %H:%M")


def add_seconds(base: datetime, seconds: int) -> datetime:
    try:
        return base + timedelta(seconds=seconds)
    except OverflowError:
        return datetime(9999, 12, 31, tzinfo=timezone.utc)


def parse_int(text: str | None) -> int | None:
    """Аналог JS parseInt(text, 10): ведущее целое, иначе None (NaN)."""
    if not text:
        return None
    m = re.match(r"\s*([+-]?[0-9]+)", text)
    if not m:
        return None
    return int(m.group(1))


def parse_time(text: str | None) -> int | None:
    if not text:
        return None
    t = str(text).strip().lower()
    if not t:
        return None
    if re.fullmatch(r"[0-9]+", t):
        return min(int(t), MAX_SECONDS)
    if not TIME_TOKEN.match(t):
        return None
    total = 0
    for num, unit in TIME_PARSE.findall(t):
        total += int(num) * UNITS.get(unit.lower(), 0)
    return min(total, MAX_SECONDS) if total else None


def humanize_time(seconds: int | None) -> str:
    if not seconds:
        return "навсегда"
    parts: list[str] = []
    for unit, label in (("y", "г"), ("w", "нед"), ("d", "д"), ("h", "ч"), ("m", "мин"), ("s", "с")):
        val = seconds // UNITS[unit]
        seconds -= val * UNITS[unit]
        if val:
            parts.append(f"{val}{label}")
    return " ".join(parts) or "0с"


def normalize_until(seconds: int | None) -> datetime | None:
    if seconds is None:
        return None
    if seconds < 30:
        seconds = 60
    seconds = min(seconds, 366 * 86400)
    return now_utc() + timedelta(seconds=seconds)


def fmt_user(user_id: int, username: str | None, first_name: str | None) -> str:
    name = esc(first_name or "пользователь")
    if username:
        return f'<a href="tg://user?id={user_id}">{name}</a> (@{esc(username)})'
    return f'<a href="tg://user?id={user_id}">{name}</a> (ID: <code>{user_id}</code>)'


def split_args(args_text: str | None, has_reply: bool) -> tuple[str, str, int | None]:
    """-> (target, reason, duration)."""
    raw = (args_text or "").strip()
    if not raw:
        return "", "Не указана", None

    parts = raw.split()
    if has_reply:
        target, rest = "", parts
    else:
        target, rest = parts[0], parts[1:]

    duration: int | None = None
    reason_words: list[str] = []
    for token in rest:
        if duration is None and TIME_TOKEN.match(token):
            parsed = parse_time(token)
            if parsed:
                duration = parsed
                continue
        reason_words.append(token)

    reason = " ".join(reason_words).strip() or "Не указана"
    return target, reason, duration


def build_message_link(chat_id: int | None, message_id: int | None, thread_id: int | None = None) -> str | None:
    if not chat_id or not message_id:
        return None
    if chat_id > 0:
        return None
    s = str(chat_id)
    internal = s[4:] if s.startswith("-100") else s.lstrip("-")
    if thread_id:
        return f"https://t.me/c/{internal}/{thread_id}/{message_id}"
    return f"https://t.me/c/{internal}/{message_id}"


def clip(text: str, limit: int = 4000) -> str:
    """Обрезка по границе строки (теги внутри строк закрыты, HTML не ломается)."""
    if len(text) <= limit:
        return text
    cut = text[:limit]
    nl = cut.rfind("\n")
    if nl > 0:
        cut = cut[:nl]
    return cut + "\n... (обрезано)"
