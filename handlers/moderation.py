"""/warn /unwarn /warns /mute /unmute /kick /ban /unban /clear /history /whois."""
from __future__ import annotations

from aiogram import Bot, Router
from aiogram.filters import Command
from aiogram.types import Message
from sqlalchemy.ext.asyncio import AsyncSession

from db.repositories.admins import get_admin
from db.repositories.modlogs import add_mod_log
from db.repositories.punishments import get_active_punishments, get_user_history
from db.repositories.users import get_known_user
from db.repositories.warns import get_active_warns
from config import Config
from middlewares.command_gate import CommandGateMiddleware, split_command
from services.context import CommandContext, ensure_bot_rights, real_reply, resolve_target
from services.moderation import ModerationService, TargetInfo
from services.permissions import can_act, rank_at_least
from services.utils import clip, esc, fmt_dt, parse_int, split_args

router = Router(name="moderation")
router.message.middleware(CommandGateMiddleware())

ACTION_COMMANDS = ("warn", "unwarn", "warns", "mute", "unmute", "kick", "ban", "unban")


@router.message(Command(*ACTION_COMMANDS, ignore_case=True))
async def cmd_action(message: Message, ctx: CommandContext, session: AsyncSession, bot: Bot) -> None:
    cmd, _, _ = split_command(message.text)

    if not ctx.is_owner and not rank_at_least(ctx.actor_rank, "junior"):
        await message.answer("[X] Нет доступа")
        return
    if cmd in ("ban", "unban") and not ctx.is_owner and not rank_at_least(ctx.actor_rank, "senior"):
        await message.answer("[X] Недостаточно прав")
        return

    reply = real_reply(message)
    has_reply = reply is not None
    target, reason, duration = split_args(ctx.args, has_reply)

    if not target and not has_reply:
        await message.answer("Юзер не найден, ответьте реплаем или укажите ID/@username")
        return

    resolved = await resolve_target(bot, session, message, target, ctx.chat_id)
    if resolved is None:
        await message.answer("Юзер не найден, ответьте реплаем или укажите ID")
        return

    ok, msg = await can_act(session, bot, ctx.sender_id, resolved.id, ctx.chat_id, ctx.owner_id, ctx.bot_id)
    if not ok:
        await message.answer(f"[X] {msg}")
        return

    if not await ensure_bot_rights(bot, ctx.chat_id, ctx.bot_id):
        await message.answer("Дайте боту права администратора")
        return

    in_group = message.chat.type != "private"
    link_message_id = reply.message_id if has_reply else message.message_id
    target_info = TargetInfo(
        username=resolved.username,
        first_name=resolved.first_name,
        call_chat_id=message.chat.id if in_group else None,
        call_message_id=link_message_id if in_group else None,
        call_thread_id=(message.message_thread_id or None) if in_group else None,
    )

    svc = ModerationService(bot, session)
    chat_id, tid, sid, src = ctx.chat_id, resolved.id, ctx.sender_id, ctx.source

    if cmd == "warn":
        result = await svc.warn(chat_id, tid, sid, reason, duration, src, target_info)
    elif cmd == "unwarn":
        result = await svc.unwarn(chat_id, tid, sid, src, target_info)
    elif cmd == "warns":
        result = await svc.warns_list(chat_id, tid)
    elif cmd == "mute":
        result = await svc.mute(chat_id, tid, sid, reason, duration, src, target_info)
    elif cmd == "unmute":
        result = await svc.unmute(chat_id, tid, sid, src, target_info)
    elif cmd == "kick":
        result = await svc.kick(chat_id, tid, sid, reason, src, target_info)
    elif cmd == "ban":
        result = await svc.ban(chat_id, tid, sid, reason, duration, src, target_info)
    else:  # unban
        result = await svc.unban(chat_id, tid, sid, src, target_info)

    if cmd == "warns" or ctx.source == "pm":
        await message.answer(result)


@router.message(Command("clear", ignore_case=True))
async def cmd_clear(message: Message, ctx: CommandContext, session: AsyncSession, bot: Bot, config: Config) -> None:
    if not ctx.is_owner and not rank_at_least(ctx.actor_rank, "junior"):
        await message.answer("[X] Нет доступа")
        return
    reply = real_reply(message)
    if reply is None:
        await message.answer("Ответьте реплаем на сообщение")
        return

    n = parse_int(ctx.args)
    if n is None or n <= 0:
        await message.answer("Формат: /clear N (реплай)")
        return

    # ID сообщений ЛС и группы не связаны: в ЛС команда удалила бы случайные сообщения группы
    if ctx.source != "group":
        await message.answer("Команда работает только в группе")
        return

    n = min(n, config.clear_max)
    start_id = reply.message_id
    deleted = 0
    for i in range(n):
        try:
            await bot.delete_message(chat_id=ctx.chat_id, message_id=start_id + i)
            deleted += 1
        except Exception:
            pass
    try:
        await bot.delete_message(chat_id=message.chat.id, message_id=message.message_id)
    except Exception:
        pass

    await add_mod_log(session, ctx.chat_id, ctx.sender_id, None, "clear", f"Удалено: {deleted}", None, ctx.source)
    await message.answer(f"[CLEAR] Удалено: {deleted}")


@router.message(Command("history", ignore_case=True))
async def cmd_history(message: Message, ctx: CommandContext, session: AsyncSession, bot: Bot) -> None:
    if not ctx.is_owner and not rank_at_least(ctx.actor_rank, "junior"):
        await message.answer("[X] Недостаточно прав")
        return
    has_reply = real_reply(message) is not None
    target, _, _ = split_args(ctx.args, has_reply)
    resolved = await resolve_target(bot, session, message, target, ctx.chat_id)
    if resolved is None:
        await message.answer("Юзер не найден")
        return
    hist = await get_user_history(session, ctx.chat_id, resolved.id, 20)
    if not hist:
        await message.answer("История пуста")
        return
    lines = [f"[HISTORY] <code>{resolved.id}</code>:"]
    for h in hist:
        lines.append(
            f"- {h.type} | {esc(h.reason) if h.reason else '-'} | до {fmt_dt(h.until)} | админ <code>{h.admin_id}</code>"
        )
    await message.answer(clip("\n".join(lines)))


@router.message(Command("whois", ignore_case=True))
async def cmd_whois(message: Message, ctx: CommandContext, session: AsyncSession, bot: Bot) -> None:
    if not ctx.is_owner and not rank_at_least(ctx.actor_rank, "junior"):
        await message.answer("[X] Недостаточно прав")
        return
    has_reply = real_reply(message) is not None
    target, _, _ = split_args(ctx.args, has_reply)
    resolved = await resolve_target(bot, session, message, target, ctx.chat_id)
    if resolved is None:
        await message.answer("Юзер не найден")
        return

    known = await get_known_user(session, ctx.chat_id, resolved.id)
    warns = await get_active_warns(session, ctx.chat_id, resolved.id)
    puns = await get_active_punishments(session, ctx.chat_id, resolved.id)
    adm = await get_admin(session, resolved.id, ctx.chat_id)

    lines = ["[USER] Карточка"]
    if known:
        lines.append(f"Имя: {esc(known.first_name) if known.first_name else '-'}")
        lines.append(f"Username: @{esc(known.username)}" if known.username else "Username: -")
        lines.append(f"Последний раз: {fmt_dt(known.last_seen)}")
    lines.append(f"ID: <code>{resolved.id}</code>")
    if adm:
        lines.append(f"Ранг: <b>{adm.rank}</b>")
    lines.append(f"Активных варнов: {len(warns)}")
    if puns:
        for p in puns:
            lines.append(f"- {p.type} до {fmt_dt(p.until)}")
    else:
        lines.append("Активных наказаний нет")
    await message.answer("\n".join(lines))
