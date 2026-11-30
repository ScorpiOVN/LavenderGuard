"""/dumpdb /wipedb - только владелец, только ЛС. Работают без привязанной группы."""
from __future__ import annotations

import json
import logging
from datetime import datetime, timezone

from aiogram import Router
from aiogram.filters import Command
from aiogram.types import BufferedInputFile, Message
from sqlalchemy import delete, inspect, select
from sqlalchemy.ext.asyncio import AsyncSession

from config import Config
from db.models import ALL_MODELS, Admin, KnownUser, ModLog, Punishment, Settings, Warn
from middlewares.command_gate import split_command
from services.utils import esc

log = logging.getLogger(__name__)
router = Router(name="owner")

# Имена таблиц и ключей в дампе - как в Serverless-версии (/dumpdb), чтобы файлы были взаимозаменяемы
DUMP_TABLES = (
    ("settings", Settings),
    ("admins", Admin),
    ("warns", Warn),
    ("punishments", Punishment),
    ("mod_logs", ModLog),
    ("known_users", KnownUser),
)


def _camel(name: str) -> str:
    head, *tail = name.split("_")
    return head + "".join(p.capitalize() for p in tail)


def _iso(dt: datetime) -> str:
    dt = dt.astimezone(timezone.utc)
    return dt.strftime("%Y-%m-%dT%H:%M:%S.") + f"{dt.microsecond // 1000:03d}Z"


def _row_to_dict(obj) -> dict:
    out = {}
    for col in inspect(type(obj)).columns:
        value = getattr(obj, col.key)
        out[_camel(col.key)] = _iso(value) if isinstance(value, datetime) else value
    return out


async def _guard(message: Message, config: Config) -> bool:
    """True, если команду можно выполнять."""
    if not message.from_user or message.from_user.is_bot:
        return False
    if message.chat.type != "private":
        await message.answer("Только в ЛС")
        return False
    if config.owner_id == 0 or message.from_user.id != config.owner_id:
        await message.answer("[X] Только владелец")
        return False
    return True


@router.message(Command("dumpdb", ignore_case=True))
async def cmd_dumpdb(message: Message, session: AsyncSession, config: Config) -> None:
    if not await _guard(message, config):
        return
    try:
        dump: dict = {"exported_at": _iso(datetime.now(timezone.utc))}
        for name, model in DUMP_TABLES:
            rows = (await session.execute(select(model))).scalars().all()
            dump[name] = [_row_to_dict(r) for r in rows]
        payload = json.dumps(dump, ensure_ascii=False, indent=2)
        data = payload.encode("utf-8")
        filename = f"lavender_dump_{int(datetime.now(timezone.utc).timestamp() * 1000)}.json"

        try:
            await message.answer_document(
                BufferedInputFile(data, filename=filename),
                caption=f"[DUMP] Экспорт БД\nРазмер: {len(data)} байт",
            )
        except Exception:
            chunk = 3000
            for i in range(0, len(payload), chunk):
                await message.answer(f"<pre>{esc(payload[i:i + chunk])}</pre>")
    except Exception as e:
        log.exception("dumpdb failed")
        await message.answer(f"[X] Ошибка дампа: {esc(e)}")


@router.message(Command("wipedb", ignore_case=True))
async def cmd_wipedb(message: Message, session: AsyncSession, config: Config) -> None:
    if not await _guard(message, config):
        return
    _, args, _ = split_command(message.text)

    if args != "confirm":
        await message.answer(
            "<b>[WARNING]</b> Команда удалит ВСЕ данные из БД:\n"
            "- settings\n- admins\n- warns\n- punishments\n- mod_logs\n- known_users\n\n"
            "Если уверен — отправь:\n<code>/wipedb confirm</code>\n\n"
            "Рекомендуется сначала сделать <code>/dumpdb</code>."
        )
        return

    try:
        for model in ALL_MODELS:
            await session.execute(delete(model))
        await message.answer("[OK] Все таблицы очищены. Группу нужно привязать заново через /setgroup")
    except Exception as e:
        log.exception("wipedb failed")
        await message.answer(f"[X] Ошибка очистки: {esc(e)}")
