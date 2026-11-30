from __future__ import annotations

from sqlalchemy import delete, select
from sqlalchemy.ext.asyncio import AsyncSession

from db.models import Admin
from services.utils import now_utc


async def get_admin(session: AsyncSession, user_id: int, chat_id: int) -> Admin | None:
    return await session.get(Admin, (user_id, chat_id))


async def list_admins(session: AsyncSession, chat_id: int) -> list[Admin]:
    result = await session.execute(select(Admin).where(Admin.chat_id == chat_id))
    return list(result.scalars().all())


async def upsert_admin(session: AsyncSession, user_id: int, chat_id: int, rank: str, added_by: int) -> None:
    obj = await session.get(Admin, (user_id, chat_id))
    if obj is not None:
        obj.rank = rank
        obj.added_by = added_by
        obj.added_at = now_utc()
    else:
        session.add(Admin(user_id=user_id, chat_id=chat_id, rank=rank, added_by=added_by, added_at=now_utc()))
    await session.flush()


async def delete_admin(session: AsyncSession, user_id: int, chat_id: int) -> None:
    await session.execute(delete(Admin).where(Admin.user_id == user_id, Admin.chat_id == chat_id))
