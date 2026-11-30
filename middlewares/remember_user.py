from __future__ import annotations

from typing import Any, Awaitable, Callable

from aiogram import BaseMiddleware
from aiogram.types import Message

from db.repositories.settings import get_settings
from db.repositories.users import remember_user
from services.context import GROUP_TYPES


class RememberUserMiddleware(BaseMiddleware):
    """Запоминает автора каждого сообщения в привязанной группе (known_users)."""

    async def __call__(
        self,
        handler: Callable[[Message, dict[str, Any]], Awaitable[Any]],
        event: Message,
        data: dict[str, Any],
    ) -> Any:
        user = event.from_user
        if user and not user.is_bot and event.chat.type in GROUP_TYPES:
            session = data["session"]
            try:
                if await get_settings(session, event.chat.id):
                    await remember_user(session, user.id, event.chat.id, user.username, user.first_name)
            except Exception:
                pass  # как try/catch в оригинале: сбой запоминания не должен ронять обработку
        return await handler(event, data)
