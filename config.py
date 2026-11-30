"""Конфигурация из переменных окружения (.env)."""
from __future__ import annotations

import os
from dataclasses import dataclass

try:
    from dotenv import load_dotenv

    load_dotenv()
except ImportError:  # python-dotenv необязателен, если переменные заданы окружением
    pass


def _int(name: str, default: int) -> int:
    raw = os.getenv(name)
    if raw is None or raw.strip() == "":
        return default
    return int(raw)


@dataclass(frozen=True)
class Config:
    bot_token: str
    owner_id: int
    database_url: str
    timezone: str = "UTC"
    log_level: str = "INFO"
    throttle_limit: int = 5
    throttle_period: int = 10
    cleanup_interval: int = 3600
    clear_max: int = 100


def load_config() -> Config:
    token = os.getenv("BOT_TOKEN", "").strip()
    if not token:
        raise RuntimeError("BOT_TOKEN не задан (см. .env.example)")

    database_url = os.getenv("DATABASE_URL", "").strip() or "sqlite+aiosqlite:///data/lavender.db"

    return Config(
        bot_token=token,
        owner_id=_int("OWNER_ID", 0),
        database_url=database_url,
        timezone=os.getenv("TIMEZONE", "UTC").strip() or "UTC",
        log_level=os.getenv("LOG_LEVEL", "INFO").strip().upper() or "INFO",
        throttle_limit=_int("THROTTLE_LIMIT", 5),
        throttle_period=_int("THROTTLE_PERIOD", 10),
        cleanup_interval=_int("CLEANUP_INTERVAL", 3600),
        clear_max=_int("CLEAR_MAX", 100),
    )
