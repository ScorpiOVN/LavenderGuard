from __future__ import annotations

from datetime import datetime

from sqlalchemy import delete, or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from db.models import Punishment
from services.utils import now_utc


async def add_punishment(
    session: AsyncSession,
    chat_id: int,
    user_id: int,
    admin_id: int,
    type_: str,
    reason: str | None,
    until: datetime | None,
) -> None:
    session.add(
        Punishment(
            chat_id=chat_id,
            user_id=user_id,
            admin_id=admin_id,
            type=type_,
            reason=reason,
            until=until,
            created_at=now_utc(),
        )
    )
    await session.flush()


async def get_active_punishments(
    session: AsyncSession, chat_id: int, user_id: int, type_: str | None = None
) -> list[Punishment]:
    now = now_utc()
    stmt = select(Punishment).where(
        Punishment.chat_id == chat_id,
        Punishment.user_id == user_id,
        or_(Punishment.until.is_(None), Punishment.until > now),
    )
    if type_:
        stmt = stmt.where(Punishment.type == type_)
    result = await session.execute(stmt.order_by(Punishment.id))
    return list(result.scalars().all())


async def clear_punishments(session: AsyncSession, chat_id: int, user_id: int, type_: str) -> None:
    await session.execute(
        delete(Punishment).where(
            Punishment.chat_id == chat_id, Punishment.user_id == user_id, Punishment.type == type_
        )
    )


async def get_user_history(session: AsyncSession, chat_id: int, user_id: int, limit: int = 20) -> list[Punishment]:
    result = await session.execute(
        select(Punishment)
        .where(Punishment.chat_id == chat_id, Punishment.user_id == user_id)
        .order_by(Punishment.created_at.desc(), Punishment.id.desc())
        .limit(limit)
    )
    return list(result.scalars().all())
