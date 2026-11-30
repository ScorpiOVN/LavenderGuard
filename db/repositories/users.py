from __future__ import annotations

from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from db.models import KnownUser
from services.utils import esc, now_utc

# Не пишем last_seen в БД чаще, чем раз в N секунд (в оригинале - на каждое сообщение)
LAST_SEEN_RESOLUTION = 60


async def get_known_user(session: AsyncSession, chat_id: int, user_id: int) -> KnownUser | None:
    return await session.get(KnownUser, (user_id, chat_id))


async def remember_user(
    session: AsyncSession, user_id: int, chat_id: int, username: str | None, first_name: str | None
) -> None:
    now = now_utc()
    row = await session.get(KnownUser, (user_id, chat_id))
    if row is None:
        try:
            async with session.begin_nested():
                session.add(
                    KnownUser(user_id=user_id, chat_id=chat_id, username=username, first_name=first_name, last_seen=now)
                )
        except IntegrityError:
            pass  # параллельное сообщение того же пользователя уже создало запись
        return

    stale = row.last_seen is None or (now - row.last_seen).total_seconds() >= LAST_SEEN_RESOLUTION
    if stale or row.username != username or row.first_name != first_name:
        row.username = username
        row.first_name = first_name
        row.last_seen = now
        await session.flush()


async def find_user_by_username(session: AsyncSession, chat_id: int, username: str) -> KnownUser | None:
    clean = username.lstrip("@").lower()
    result = await session.execute(
        select(KnownUser).where(KnownUser.chat_id == chat_id, func.lower(KnownUser.username) == clean).limit(1)
    )
    return result.scalars().first()


async def get_user_display(session: AsyncSession, chat_id: int, user_id: int) -> str:
    """HTML-безопасное отображение: @username, имя или <code>ID</code>."""
    row = await get_known_user(session, chat_id, user_id)
    if row is None:
        return f"<code>{user_id}</code>"
    if row.username:
        return f"@{esc(row.username)}"
    if row.first_name:
        return esc(row.first_name)
    return f"<code>{user_id}</code>"
