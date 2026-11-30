"""Порт tgcloud/lib/dispatcher.js: контекст команды и поиск цели."""
from __future__ import annotations

import re
from dataclasses import dataclass

from aiogram import Bot
from aiogram.types import Chat, Message
from sqlalchemy.ext.asyncio import AsyncSession

from db.models import Settings
from db.repositories.settings import get_bound_chat, get_settings
from db.repositories.users import find_user_by_username

GROUP_TYPES = ("group", "supergroup")


@dataclass
class CommandContext:
    """Данные, которые гейт-мидлварь кладёт в handler."""

    chat_id: int  # группа, над которой выполняется команда
    settings: Settings
    source: str  # 'group' | 'pm'
    sender_id: int
    owner_id: int
    is_owner: bool
    actor_rank: str | None
    bot_id: int
    args: str  # аргументы, пробелы схлопнуты (как argsText в оригинале)
    raw_args: str  # аргументы как есть (с переносами строк)


@dataclass
class Target:
    id: int
    username: str | None
    first_name: str | None


async def get_context(session: AsyncSession, message: Message) -> tuple[int | None, Settings | None, str]:
    if message.chat.type in GROUP_TYPES:
        settings = await get_settings(session, message.chat.id)
        if settings is None:
            return None, None, "group"
        return message.chat.id, settings, "group"
    bound = await get_bound_chat(session)
    if bound is None:
        return None, None, "pm"
    return bound.chat_id, bound, "pm"


def real_reply(message: Message) -> Message | None:
    """reply_to_message, но без «ответа» на служебное сообщение корня топика форума."""
    reply = message.reply_to_message
    if reply is None:
        return None
    if message.is_topic_message and reply.message_id == message.message_thread_id:
        return None
    return reply


def chat_from_reply(message: Message) -> Chat | None:
    """Чат-источник из реплая: sender_chat, либо origin пересланного сообщения."""
    reply = message.reply_to_message
    if reply is None:
        return None
    if reply.sender_chat:
        return reply.sender_chat
    origin = reply.forward_origin
    if origin is not None:
        return getattr(origin, "chat", None) or getattr(origin, "sender_chat", None)
    return None


async def resolve_target(
    bot: Bot, session: AsyncSession, message: Message, arg: str | None, chat_id: int
) -> Target | None:
    reply = real_reply(message)
    if reply is not None and reply.from_user:
        u = reply.from_user
        return Target(u.id, u.username, u.first_name)

    if arg and arg.startswith("@"):
        known = await find_user_by_username(session, chat_id, arg)
        if known:
            return Target(known.user_id, known.username, known.first_name)
        return None

    if arg and re.fullmatch(r"-?[0-9]+", arg):
        uid = int(arg)
        try:
            member = await bot.get_chat_member(chat_id=chat_id, user_id=uid)
            if member.user:
                return Target(member.user.id, member.user.username, member.user.first_name)
        except Exception:
            pass
        return None

    return None


async def ensure_bot_rights(bot: Bot, chat_id: int, bot_id: int) -> bool:
    try:
        me = await bot.get_chat_member(chat_id=chat_id, user_id=bot_id)
        return me.status in ("administrator", "creator")
    except Exception:
        return False
