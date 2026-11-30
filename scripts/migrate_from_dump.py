"""Перенос данных из Serverless-версии в PostgreSQL/SQLite.

У Serverless нет доступа к файлу SQLite, поэтому источник - JSON-дамп,
который старый бот отдаёт командой /dumpdb (владелец, в ЛС).

Использование (из корня проекта):
    python -m scripts.migrate_from_dump lavender_dump_1700000000000.json
    python -m scripts.migrate_from_dump dump.json --database-url postgresql+asyncpg://u:p@host/db
    python -m scripts.migrate_from_dump dump.json --wipe       # очистить таблицы перед импортом
    python -m scripts.migrate_from_dump dump.json --dry-run    # только проверка, без записи

Скрипт понимает ключи и в camelCase (как отдаёт Drizzle: chatId), и в snake_case,
а время - в ISO-строках, unix-секундах и unix-миллисекундах.
"""
from __future__ import annotations

import argparse
import asyncio
import json
import re
import sys
from datetime import datetime, timezone
from pathlib import Path

from sqlalchemy import func, insert, inspect, select, text
from sqlalchemy.ext.asyncio import AsyncConnection

from db.models import Admin, KnownUser, ModLog, Punishment, Settings, Warn
from db.session import create_engine, init_db

# (ключ в дампе, модель, обязательные поля, поля-даты)
TABLES = (
    ("settings", Settings, ("chat_id",), ()),
    ("admins", Admin, ("user_id", "chat_id", "rank"), ("added_at",)),
    ("warns", Warn, ("id", "chat_id", "user_id", "admin_id"), ("until", "created_at")),
    ("punishments", Punishment, ("id", "chat_id", "user_id", "admin_id", "type"), ("until", "created_at")),
    ("mod_logs", ModLog, ("id", "chat_id", "admin_id", "action"), ("created_at",)),
    ("known_users", KnownUser, ("user_id", "chat_id"), ("last_seen",)),
)
KEY_ALIASES = {"modLogs": "mod_logs", "knownUsers": "known_users"}
SERIAL_TABLES = ("warns", "punishments", "mod_logs")
CHUNK = 1000


def to_snake(key: str) -> str:
    return re.sub(r"(?<!^)(?=[A-Z])", "_", key).lower()


def parse_dt(value):
    if value is None or value == "":
        return None
    if isinstance(value, (int, float)) or (isinstance(value, str) and re.fullmatch(r"\d+(\.\d+)?", value.strip())):
        n = float(value)
        if n > 1e11:  # миллисекунды
            n /= 1000
        return datetime.fromtimestamp(n, tz=timezone.utc)
    dt = datetime.fromisoformat(str(value).strip().replace("Z", "+00:00"))
    return dt if dt.tzinfo else dt.replace(tzinfo=timezone.utc)


def normalize(raw_rows: list[dict], model, required, dt_fields) -> tuple[list[dict], int]:
    columns = {c.key: c for c in inspect(model).columns}
    rows, skipped = [], 0
    for raw in raw_rows:
        d = {to_snake(k): v for k, v in raw.items() if to_snake(k) in columns}
        for f in dt_fields:
            if f in d:
                d[f] = parse_dt(d[f])
        if any(d.get(f) in (None, "") for f in required):
            skipped += 1
            continue
        for name, col in columns.items():  # единый набор ключей для executemany
            if name not in d:
                has_default = col.default is not None and col.default.is_scalar
                d[name] = col.default.arg if has_default else None
        rows.append(d)
    return rows, skipped


def dedupe(rows: list[dict], key_fields: tuple[str, ...], order_field: str) -> tuple[list[dict], int]:
    """В Serverless-схеме у admins/known_users не было уникальности - оставляем самую свежую запись."""
    best: dict[tuple, dict] = {}
    for r in rows:
        k = tuple(r[f] for f in key_fields)
        cur = best.get(k)
        floor = datetime.min.replace(tzinfo=timezone.utc)
        if cur is None or (r.get(order_field) or floor) >= (cur.get(order_field) or floor):
            best[k] = r
    return list(best.values()), len(rows) - len(best)


async def reset_sequences(conn: AsyncConnection) -> None:
    if conn.dialect.name != "postgresql":
        return
    for table in SERIAL_TABLES:
        await conn.execute(
            text(
                f"SELECT setval(pg_get_serial_sequence('{table}', 'id'), "
                f"(SELECT COALESCE(MAX(id), 0) + 1 FROM {table}), false)"
            )
        )


async def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("dump", type=Path, help="JSON-файл из /dumpdb")
    ap.add_argument("--database-url", help="по умолчанию DATABASE_URL из окружения/.env")
    ap.add_argument("--wipe", action="store_true", help="очистить таблицы перед импортом")
    ap.add_argument("--dry-run", action="store_true", help="разобрать дамп и показать итоги, ничего не записывая")
    args = ap.parse_args()

    data = json.loads(args.dump.read_text(encoding="utf-8"))
    data = {KEY_ALIASES.get(k, k): v for k, v in data.items()}

    prepared: dict[str, list[dict]] = {}
    print(f"Дамп: {args.dump} (exported_at={data.get('exported_at', '?')})")
    for key, model, required, dt_fields in TABLES:
        rows, skipped = normalize(data.get(key) or [], model, required, dt_fields)
        dups = 0
        if key == "admins":
            rows, dups = dedupe(rows, ("user_id", "chat_id"), "added_at")
        elif key == "known_users":
            rows, dups = dedupe(rows, ("user_id", "chat_id"), "last_seen")
        prepared[key] = rows
        extra = f", пропущено неполных: {skipped}" if skipped else ""
        extra += f", слито дублей: {dups}" if dups else ""
        print(f"  {key:12} {len(rows):6} строк{extra}")

    if args.dry_run:
        print("Dry-run: запись не выполнялась.")
        return 0

    url = args.database_url or load_config_url()
    engine = create_engine(url)
    await init_db(engine)

    async with engine.begin() as conn:
        non_empty = []
        for key, model, *_ in TABLES:
            n = (await conn.execute(select(func.count()).select_from(model.__table__))).scalar_one()
            if n:
                non_empty.append((key, n))
        if non_empty and not args.wipe:
            print("В целевой БД уже есть данные:", ", ".join(f"{k}={n}" for k, n in non_empty))
            print("Запустите с --wipe, чтобы очистить таблицы перед импортом.")
            return 1
        if args.wipe:
            for key, model, *_ in reversed(TABLES):
                await conn.execute(model.__table__.delete())

        for key, model, *_ in TABLES:
            rows = prepared[key]
            for i in range(0, len(rows), CHUNK):
                await conn.execute(insert(model.__table__), rows[i : i + CHUNK])
        await reset_sequences(conn)

    await engine.dispose()
    print("Готово: данные перенесены, последовательности id синхронизированы.")
    return 0


def load_config_url() -> str:
    import os

    from dotenv import load_dotenv

    load_dotenv()
    return os.getenv("DATABASE_URL", "").strip() or "sqlite+aiosqlite:///data/lavender.db"


if __name__ == "__main__":
    sys.exit(asyncio.run(main()))
