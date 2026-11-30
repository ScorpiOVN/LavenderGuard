"""Фоновая очистка истёкших варнов.

В Serverless removeExpiredWarns() вызывался на каждое входящее сообщение.
Активные варны и так фильтруются по `until`, так что достаточно периодической чистки.
"""
from __future__ import annotations

import asyncio
import logging

from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from db.repositories.warns import remove_expired_warns

log = logging.getLogger(__name__)


async def cleanup_loop(session_factory: async_sessionmaker[AsyncSession], interval: int) -> None:
    while True:
        try:
            async with session_factory() as session:
                removed = await remove_expired_warns(session)
                await session.commit()
            if removed:
                log.info("Removed %d expired warns", removed)
        except asyncio.CancelledError:
            raise
        except Exception:
            log.exception("Warn cleanup failed")
        await asyncio.sleep(interval)
