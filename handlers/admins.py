"""/addadmin /deladmin /setrank - управление администраторами (только ЛС, senior+)."""
from __future__ import annotations

from aiogram import Bot, Router
from aiogram.filters import Command
from aiogram.types import Message
from sqlalchemy.ext.asyncio import AsyncSession

from db.repositories.admins import delete_admin, get_admin, upsert_admin
from db.repositories.users import get_user_display
from middlewares.command_gate import CommandGateMiddleware, split_command
from services.context import CommandContext, resolve_target
from services.permissions import VALID_RANKS, rank_at_least

router = Router(name="admins")
router.message.middleware(CommandGateMiddleware())


@router.message(Command("addadmin", "deladmin", "setrank", ignore_case=True))
async def cmd_admin_manage(message: Message, ctx: CommandContext, session: AsyncSession, bot: Bot) -> None:
    cmd, _, _ = split_command(message.text)

    if message.chat.type != "private":
        await message.answer("Только в ЛС")
        return
    if not ctx.is_owner and not rank_at_least(ctx.actor_rank, "senior"):
        await message.answer("[X] Недостаточно прав")
        return

    parts = ctx.args.split()
    if not parts:
        await message.answer(f"Формат: /{cmd} @user [rank]")
        return
    resolved = await resolve_target(bot, session, message, parts[0], ctx.chat_id)
    if resolved is None:
        await message.answer("Юзер не найден")
        return

    who = await get_user_display(session, ctx.chat_id, resolved.id)
    rank_arg = parts[1] if len(parts) > 1 else None

    if cmd == "addadmin":
        rank = rank_arg or "junior"
        if rank not in VALID_RANKS:
            await message.answer(f"Доступные ранги: {', '.join(VALID_RANKS)}")
            return
        await upsert_admin(session, resolved.id, ctx.chat_id, rank, ctx.sender_id)
        await message.answer(f"[OK] Назначен: <code>{resolved.id}</code> ({rank})")
        notify_text = f"[ADMIN] {who} назначен администратором с рангом <b>{rank}</b>"
    elif cmd == "deladmin":
        await delete_admin(session, resolved.id, ctx.chat_id)
        await message.answer(f"[OK] Удалён: <code>{resolved.id}</code>")
        notify_text = f"[ADMIN] {who} снят с администраторов"
    else:  # setrank
        rank = rank_arg
        if rank not in VALID_RANKS:
            await message.answer(f"Доступные ранги: {', '.join(VALID_RANKS)}")
            return
        if not await get_admin(session, resolved.id, ctx.chat_id):
            await message.answer("Юзер не админ")
            return
        await upsert_admin(session, resolved.id, ctx.chat_id, rank, ctx.sender_id)
        await message.answer(f"[OK] Новый ранг: <code>{resolved.id}</code> -> <b>{rank}</b>")
        notify_text = f"[ADMIN] {who}: ранг изменён на <b>{rank}</b>"

    try:
        await bot.send_message(chat_id=ctx.chat_id, text=notify_text)
    except Exception:
        pass
