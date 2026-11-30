"""Порт tgcloud/lib/permissions.js."""
from __future__ import annotations

from aiogram import Bot
from sqlalchemy.ext.asyncio import AsyncSession

from db.repositories.admins import get_admin
from db.repositories.settings import get_settings

RANK_LEVEL = {"owner": 100, "senior": 60, "moder": 40, "junior": 20}
VALID_RANKS = ["junior", "moder", "senior"]


def rank_at_least(actor_rank: str | None, min_rank: str) -> bool:
    if not actor_rank:
        return False
    return RANK_LEVEL.get(actor_rank, 0) >= RANK_LEVEL.get(min_rank, 0)


async def is_chat_admin(bot: Bot, chat_id: int, user_id: int) -> bool:
    try:
        member = await bot.get_chat_member(chat_id=chat_id, user_id=user_id)
        return member.status in ("administrator", "creator")
    except Exception:
        return False


async def can_act(
    session: AsyncSession,
    bot: Bot,
    admin_id: int,
    target_id: int,
    chat_id: int,
    owner_id: int,
    bot_id: int,
) -> tuple[bool, str | None]:
    if admin_id == target_id:
        return False, "Нельзя применить к себе"
    if target_id == bot_id:
        return False, "Нельзя применить к боту"

    admin = await get_admin(session, admin_id, chat_id)
    if admin is None and admin_id != owner_id:
        return False, "Нет доступа"

    settings = await get_settings(session, chat_id)
    if settings is None:
        return False, "Группа не привязана"

    if target_id == owner_id:
        return False, "Нельзя наказать владельца бота"
    if target_id == settings.owner_id:
        return False, "Нельзя наказать владельца чата"

    if admin_id != owner_id and await is_chat_admin(bot, chat_id, target_id):
        return False, "Нельзя наказать администратора чата"

    if admin_id == owner_id:
        return True, None

    target_admin = await get_admin(session, target_id, chat_id)
    if target_admin is not None:
        admin_level = RANK_LEVEL.get(admin.rank, 0)
        target_level = RANK_LEVEL.get(target_admin.rank, 0)

        if target_level > admin_level:
            return False, "Нельзя наказать того, кто выше по рангу"
        if target_level == admin_level and admin.rank not in ("senior", "owner"):
            return False, "Нельзя наказать равного по рангу"

    return True, None
