from __future__ import annotations

from sqlalchemy import delete, select
from sqlalchemy.ext.asyncio import AsyncSession

from db.models import Settings


async def get_settings(session: AsyncSession, chat_id: int) -> Settings | None:
    return await session.get(Settings, chat_id)


async def get_bound_chat(session: AsyncSession) -> Settings | None:
    """Бот привязан к одной группе: берём первую запись настроек."""
    result = await session.execute(select(Settings).order_by(Settings.chat_id).limit(1))
    return result.scalars().first()


async def upsert_settings(session: AsyncSession, chat_id: int, **fields) -> Settings:
    obj = await session.get(Settings, chat_id)
    if obj is not None:
        for key, value in fields.items():
            setattr(obj, key, value)
    else:
        obj = Settings(chat_id=chat_id, **fields)
        session.add(obj)
    await session.flush()
    return obj


async def delete_settings(session: AsyncSession, chat_id: int) -> None:
    await session.execute(delete(Settings).where(Settings.chat_id == chat_id))
