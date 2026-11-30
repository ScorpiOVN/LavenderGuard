from __future__ import annotations

from datetime import timedelta

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from db.models import ModLog
from services.utils import now_utc

# период -> сколько секунд назад (None = за всё время)
STAT_PERIODS: dict[str, int | None] = {
    "24h": 86400,
    "7d": 7 * 86400,
    "30d": 30 * 86400,
    "all": None,
}


async def add_mod_log(
    session: AsyncSession,
    chat_id: int,
    admin_id: int,
    target_id: int | None,
    action: str,
    reason: str | None,
    duration: int | None,
    source: str | None,
) -> None:
    session.add(
        ModLog(
            chat_id=chat_id,
            admin_id=admin_id,
            target_id=target_id,
            action=action,
            reason=reason,
            duration=duration,
            source=source,
            created_at=now_utc(),
        )
    )
    await session.flush()


async def get_mod_logs(session: AsyncSession, chat_id: int, limit: int = 10) -> list[ModLog]:
    result = await session.execute(
        select(ModLog)
        .where(ModLog.chat_id == chat_id)
        .order_by(ModLog.created_at.desc(), ModLog.id.desc())
        .limit(limit)
    )
    return list(result.scalars().all())


async def get_stats_by_admin(session: AsyncSession, chat_id: int) -> dict[str, dict[int, dict[str, int]]]:
    """{период: {admin_id: {действие: кол-во, '_total': всего}}} - агрегация на стороне БД."""
    now = now_utc()
    result: dict[str, dict[int, dict[str, int]]] = {}
    for label, seconds in STAT_PERIODS.items():
        stmt = (
            select(ModLog.admin_id, ModLog.action, func.count(ModLog.id), func.min(ModLog.id))
            .where(ModLog.chat_id == chat_id)
            .group_by(ModLog.admin_id, ModLog.action)
            .order_by(func.min(ModLog.id))
        )
        if seconds is not None:
            stmt = stmt.where(ModLog.created_at >= now - timedelta(seconds=seconds))
        per_admin: dict[int, dict[str, int]] = {}
        for admin_id, action, cnt, _ in (await session.execute(stmt)).all():
            entry = per_admin.setdefault(admin_id, {"_total": 0})
            entry[action] = cnt
            entry["_total"] += cnt
        result[label] = per_admin
    return result
