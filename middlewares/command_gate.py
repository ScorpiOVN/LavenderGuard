"""Общая «прихожая» для команд (шаги 6-9 из message.js).

Подключается как inner-мидлварь роутеров, поэтому срабатывает только когда
команда уже сопоставилась с хендлером. Кладёт в data['ctx'] CommandContext.
"""
from __future__ import annotations

from typing import Any, Awaitable, Callable

from aiogram import BaseMiddleware
from aiogram.types import Message

from config import Config
from db.repositories.admins import get_admin
from db.repositories.users import get_known_user
from services.context import CommandContext, get_context


def split_command(text: str) -> tuple[str, str, str]:
    """-> (cmd, args со схлопнутыми пробелами, args как есть)."""
    text = text.strip()
    parts = text.split()
    cmd = parts[0][1:].split("@")[0].lower() if parts else ""
    args = " ".join(parts[1:])
    pieces = text.split(None, 1)
    raw_args = pieces[1].strip() if len(pieces) > 1 else ""
    return cmd, args, raw_args


class CommandGateMiddleware(BaseMiddleware):
    async def __call__(
        self,
        handler: Callable[[Message, dict[str, Any]], Awaitable[Any]],
        event: Message,
        data: dict[str, Any],
    ) -> Any:
        if not event.from_user or event.from_user.is_bot or not event.text:
            return None

        session = data["session"]
        bot = data["bot"]
        config: Config = data["config"]

        chat_id, chat_settings, source = await get_context(session, event)
        if not chat_id or not chat_settings:
            if event.chat.type == "private":
                await event.answer("Группа не привязана, используйте /setgroup в ЛС")
            return None

        sender_id = event.from_user.id
        owner_id = config.owner_id
        is_owner = owner_id != 0 and sender_id == owner_id

        # В ЛС бот общается только с владельцем и участниками привязанной группы
        if source == "pm" and not is_owner:
            if not await get_known_user(session, chat_id, sender_id):
                await event.answer("[X] Доступ только для участников привязанной группы")
                return None

        if is_owner:
            actor_rank: str | None = "owner"
        else:
            admin = await get_admin(session, sender_id, chat_id)
            actor_rank = admin.rank if admin else None

        _, args, raw_args = split_command(event.text)
        data["ctx"] = CommandContext(
            chat_id=chat_id,
            settings=chat_settings,
            source=source,
            sender_id=sender_id,
            owner_id=owner_id,
            is_owner=is_owner,
            actor_rank=actor_rank,
            bot_id=bot.id,
            args=args,
            raw_args=raw_args,
        )
        return await handler(event, data)
