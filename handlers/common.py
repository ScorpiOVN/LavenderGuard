"""/start /help /rules /mywarns /admins - общие команды."""
from __future__ import annotations

from aiogram import Router
from aiogram.exceptions import TelegramBadRequest
from aiogram.filters import Command
from aiogram.types import Message
from sqlalchemy.ext.asyncio import AsyncSession

from db.repositories.admins import list_admins
from db.repositories.settings import get_settings
from db.repositories.users import get_user_display
from db.repositories.warns import get_active_warns
from middlewares.command_gate import CommandGateMiddleware
from services.context import CommandContext
from services.utils import esc, fmt_dt, humanize_time, now_utc

router = Router(name="common")
router.message.middleware(CommandGateMiddleware())


@router.message(Command("start", ignore_case=True))
async def cmd_start(message: Message) -> None:
    await message.answer(
        "- /help - список команд\n"
        "- /rules - правила чата\n"
        "- /mywarns - предупреждения\n"
        "- /admins - список админов"
    )


@router.message(Command("help", ignore_case=True))
async def cmd_help(message: Message) -> None:
    await message.answer(
        "<b>Общие</b>\n/start /mywarns /rules /admins\n\n"
        "<b>Модерация (junior+)</b>\n/warn /unwarn /warns /mute /unmute /kick /clear /history /whois\n\n"
        "<b>Senior</b>\n/ban /unban /addadmin /deladmin /setrank /setgroup /setlog /stats /logs и настройки\n\n"
    )


@router.message(Command("rules", ignore_case=True))
async def cmd_rules(message: Message, ctx: CommandContext, session: AsyncSession) -> None:
    cfg = await get_settings(session, ctx.chat_id)
    rules = (cfg.rules_text if cfg else None) or "Правила не заданы"
    text = f"<b>Правила чата</b>\n\n{rules}"
    try:
        # Текст правил задаёт админ и может содержать HTML-разметку (как и в оригинале)
        await message.answer(text)
    except TelegramBadRequest as e:
        if "parse entities" not in str(e):
            raise
        await message.answer(f"<b>Правила чата</b>\n\n{esc(rules)}")


@router.message(Command("mywarns", ignore_case=True))
async def cmd_mywarns(message: Message, ctx: CommandContext, session: AsyncSession) -> None:
    items = await get_active_warns(session, ctx.chat_id, ctx.sender_id)
    if not items:
        await message.answer("У вас нет активных предупреждений")
        return

    lines = [f"[!] У вас {len(items)} предупреждений:"]
    now = now_utc()
    for w in items:
        until_str = "бессрочно"
        if w.until:
            secs_left = max(0, int((w.until - now).total_seconds()))
            until_str = f"{humanize_time(secs_left)} (до {fmt_dt(w.until)})"
        lines.append(f"- {esc(w.reason)} — осталось: {until_str}")
    await message.answer("\n".join(lines))


@router.message(Command("admins", ignore_case=True))
async def cmd_admins(message: Message, ctx: CommandContext, session: AsyncSession) -> None:
    items = await list_admins(session, ctx.chat_id)
    if not items:
        await message.answer("Список админов пуст")
        return
    lines = ["[ADMIN] Администраторы"]
    for a in items:
        name = await get_user_display(session, ctx.chat_id, a.user_id)
        lines.append(f"- {name} - {a.rank}")
    await message.answer("\n".join(lines))
