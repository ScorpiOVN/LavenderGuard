from __future__ import annotations

from datetime import datetime

from sqlalchemy import delete, or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from db.models import Warn
from services.utils import now_utc


async def add_warn(
    session: AsyncSession, chat_id: int, user_id: int, admin_id: int, reason: str | None, until: datetime | None
) -> None:
    session.add(
        Warn(chat_id=chat_id, user_id=user_id, admin_id=admin_id, reason=reason, until=until, created_at=now_utc())
    )
    await session.flush()


async def get_active_warns(session: AsyncSession, chat_id: int, user_id: int) -> list[Warn]:
    now = now_utc()
    result = await session.execute(
        select(Warn)
        .where(Warn.chat_id == chat_id, Warn.user_id == user_id, or_(Warn.until.is_(None), Warn.until > now))
        .order_by(Warn.id)
    )
    return list(result.scalars().all())


async def remove_last_warn(session: AsyncSession, chat_id: int, user_id: int) -> bool:
    now = now_utc()
    result = await session.execute(
        select(Warn)
        .where(Warn.chat_id == chat_id, Warn.user_id == user_id, or_(Warn.until.is_(None), Warn.until > now))
        .order_by(Warn.created_at.desc(), Warn.id.desc())
        .limit(1)
    )
    last = result.scalars().first()
    if last is None:
        return False
    await session.delete(last)
    await session.flush()
    return True


async def clear_warns(session: AsyncSession, chat_id: int, user_id: int) -> None:
    await session.execute(delete(Warn).where(Warn.chat_id == chat_id, Warn.user_id == user_id))


async def remove_expired_warns(session: AsyncSession) -> int:
    result = await session.execute(delete(Warn).where(Warn.until.is_not(None), Warn.until <= now_utc()))
    return result.rowcount or 0
