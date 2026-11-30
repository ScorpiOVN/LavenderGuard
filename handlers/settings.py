"""Настройки группы.

`bind_router` (/setgroup) работает ДО проверки привязки группы, поэтому без гейта.
`router` - остальные команды настроек (только ЛС, senior+).
"""
from __future__ import annotations

import re

from aiogram import Bot, Router
from aiogram.filters import Command
from aiogram.types import Message
from sqlalchemy.ext.asyncio import AsyncSession

from config import Config
from db.repositories.admins import get_admin, upsert_admin
from db.repositories.settings import delete_settings, get_bound_chat, get_settings, upsert_settings
from middlewares.command_gate import CommandGateMiddleware, split_command
from services.context import CommandContext, chat_from_reply
from services.permissions import rank_at_least
from services.utils import esc, humanize_time, parse_int, parse_time

bind_router = Router(name="settings_bind")
router = Router(name="settings")
router.message.middleware(CommandGateMiddleware())


# ── /setgroup (без гейта) ──────────────────────────────────────────────────
@bind_router.message(Command("setgroup", ignore_case=True))
async def cmd_setgroup(message: Message, session: AsyncSession, bot: Bot, config: Config) -> None:
    if not message.from_user or message.from_user.is_bot:
        return
    if message.chat.type != "private":
        await message.answer("Только в ЛС")
        return

    sender_id = message.from_user.id
    owner_id = config.owner_id
    is_owner = owner_id != 0 and sender_id == owner_id
    bound = await get_bound_chat(session)

    if not is_owner:
        if bound:
            a = await get_admin(session, sender_id, bound.chat_id)
            if not rank_at_least(a.rank if a else None, "senior"):
                await message.answer("[X] Недостаточно прав")
                return
        else:
            await message.answer("[X] Недостаточно прав")
            return

    _, args, _ = split_command(message.text)
    new_chat_id: int | None = None
    title: str | None = None

    src_chat = chat_from_reply(message)
    if src_chat is not None:
        new_chat_id = src_chat.id
        title = src_chat.title
    elif args:
        if re.fullmatch(r"-?[0-9]+", args):
            new_chat_id = int(args)
        elif args.startswith("@"):
            try:
                chat = await bot.get_chat(chat_id=args)
                new_chat_id = chat.id
                title = chat.title
            except Exception as e:
                await message.answer(f"Не удалось найти чат: {esc(e)}")
                return

    if not new_chat_id:
        await message.answer("Формат: /setgroup (реплай из группы) | -100... | @username")
        return

    try:
        chat = await bot.get_chat(chat_id=new_chat_id)
        title = title or chat.title
    except Exception:
        pass

    await upsert_settings(session, new_chat_id, chat_title=title, owner_id=owner_id)
    if owner_id:
        await upsert_admin(session, owner_id, new_chat_id, "owner", owner_id)
    await message.answer(f"[OK] Группа привязана: <b>{esc(title or new_chat_id)}</b> (<code>{new_chat_id}</code>)")


# ── остальные настройки (с гейтом) ─────────────────────────────────────────
SETTINGS_COMMANDS = (
    "unsetgroup", "setlog", "unsetlog", "setwarnlimit", "setautomute",
    "setwarntime", "setmutetime", "setrules", "settings",
)


@router.message(Command(*SETTINGS_COMMANDS, ignore_case=True))
async def cmd_settings(message: Message, ctx: CommandContext, session: AsyncSession) -> None:
    cmd, _, _ = split_command(message.text)

    if message.chat.type != "private":
        await message.answer("Только в ЛС")
        return
    if not ctx.is_owner and not rank_at_least(ctx.actor_rank, "senior"):
        await message.answer("[X] Недостаточно прав")
        return

    bound = await get_bound_chat(session)
    if bound is None:
        await message.answer("Группа не привязана, используйте /setgroup")
        return
    target_chat_id = bound.chat_id
    args = ctx.args

    if cmd == "unsetgroup":
        await delete_settings(session, target_chat_id)
        await message.answer("[OK] Группа отвязана")

    elif cmd == "setlog":
        log_id: int | None = None
        src_chat = chat_from_reply(message)
        if src_chat is not None:
            log_id = src_chat.id
        elif re.fullmatch(r"-?[0-9]+", args):
            log_id = int(args)
        if not log_id:
            await message.answer("Формат: /setlog (реплай из канала) | -100...")
            return
        await upsert_settings(session, target_chat_id, log_channel_id=log_id)
        await message.answer(f"[OK] Канал логов: <code>{log_id}</code>")

    elif cmd == "unsetlog":
        await upsert_settings(session, target_chat_id, log_channel_id=None)
        await message.answer("[OK] Канал логов отключён")

    elif cmd == "setwarnlimit":
        n = parse_int(args)
        if n is None or abs(n) > 10**9:
            await message.answer("Формат: /setwarnlimit N")
            return
        await upsert_settings(session, target_chat_id, warn_limit=n)
        await message.answer(f"[OK] Лимит варнов: {n}")

    elif cmd == "setautomute":
        secs = parse_time(args)
        if not secs:
            await message.answer("Формат: /setautomute 1ч")
            return
        await upsert_settings(session, target_chat_id, auto_mute_duration=secs)
        await message.answer(f"[OK] Авто-мут: {humanize_time(secs)}")

    elif cmd == "setwarntime":
        secs = parse_time(args)
        if not secs:
            await message.answer("Формат: /setwarntime 7д")
            return
        await upsert_settings(session, target_chat_id, default_warn_time=secs)
        await message.answer(f"[OK] Время варна по умолчанию: {humanize_time(secs)}")

    elif cmd == "setmutetime":
        secs = parse_time(args)
        if not secs:
            await message.answer("Формат: /setmutetime 1ч")
            return
        await upsert_settings(session, target_chat_id, default_mute_time=secs)
        await message.answer(f"[OK] Время мута по умолчанию: {humanize_time(secs)}")

    elif cmd == "setrules":
        if not ctx.raw_args:
            await message.answer("Формат: /setrules текст правил")
            return
        # raw_args сохраняет переносы строк (в оригинале они схлопывались)
        await upsert_settings(session, target_chat_id, rules_text=ctx.raw_args)
        await message.answer("[OK] Правила обновлены")

    elif cmd == "settings":
        cfg = await get_settings(session, target_chat_id)
        await message.answer(
            f"[SETTINGS]\nГруппа: <b>{esc(cfg.chat_title or cfg.chat_id)}</b> (<code>{cfg.chat_id}</code>)\n"
            f"Owner: <code>{cfg.owner_id if cfg.owner_id is not None else '-'}</code>\n"
            f"Канал логов: <code>{cfg.log_channel_id or '-'}</code>\n"
            f"Лимит варнов: {cfg.warn_limit}\n"
            f"Авто-мут: {humanize_time(cfg.auto_mute_duration)}\n"
            f"Время варна: {humanize_time(cfg.default_warn_time)}\n"
            f"Время мута: {humanize_time(cfg.default_mute_time)}\n"
            f"Правила: {'заданы' if cfg.rules_text else '-'}"
        )
