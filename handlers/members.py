"""Приветствие новых участников (апдейт chat_member)."""
from __future__ import annotations

from aiogram import Bot, Router
from aiogram.enums import ChatMemberStatus
from aiogram.types import ChatMemberUpdated
from sqlalchemy.ext.asyncio import AsyncSession

from db.repositories.settings import get_settings
from db.repositories.users import get_known_user, remember_user
from services.utils import esc

router = Router(name="members")

_ALREADY_MEMBER = (ChatMemberStatus.MEMBER, ChatMemberStatus.ADMINISTRATOR, ChatMemberStatus.CREATOR)


@router.chat_member()
async def on_chat_member(event: ChatMemberUpdated, session: AsyncSession, bot: Bot) -> None:
    chat_id = event.chat.id
    settings = await get_settings(session, chat_id)
    if settings is None:
        return

    if event.new_chat_member.status != ChatMemberStatus.MEMBER:
        return
    if event.old_chat_member.status in _ALREADY_MEMBER:
        return

    user = event.new_chat_member.user
    if user is None or user.is_bot:
        return

    already_seen = await get_known_user(session, chat_id, user.id) is not None
    await remember_user(session, user.id, chat_id, user.username, user.first_name)
    if already_seen:
        return

    name = esc(user.first_name or "друг")
    mention = f'<a href="tg://user?id={user.id}">{name}</a>'

    text = f"Здравствуйте, {mention}!\nДобро пожаловать в <b>{esc(event.chat.title)}</b>"
    if settings.rules_text:
        text += "\n\nОзнакомьтесь с правилами чата: /rules"

    try:
        await bot.send_message(chat_id=chat_id, text=text)
    except Exception:
        pass
