"""Порт tgcloud/lib/actions.js: действия модерации и рассылка уведомлений."""
from __future__ import annotations

import logging
from dataclasses import dataclass

from aiogram import Bot
from aiogram.types import ChatPermissions
from sqlalchemy.ext.asyncio import AsyncSession

from db.repositories.modlogs import add_mod_log
from db.repositories.punishments import add_punishment, clear_punishments
from db.repositories.settings import get_settings
from db.repositories.users import get_known_user
from db.repositories.warns import add_warn, get_active_warns, remove_last_warn
from services.utils import (
    add_seconds,
    build_message_link,
    esc,
    fmt_user,
    humanize_time,
    normalize_until,
    now_utc,
)

log = logging.getLogger(__name__)

FULL_PERMISSIONS = ChatPermissions(
    can_send_messages=True,
    can_send_audios=True,
    can_send_documents=True,
    can_send_photos=True,
    can_send_videos=True,
    can_send_video_notes=True,
    can_send_voice_notes=True,
    can_send_polls=True,
    can_send_other_messages=True,
    can_add_web_page_previews=True,
)
MUTE_PERMISSIONS = ChatPermissions(can_send_messages=False)


@dataclass
class TargetInfo:
    username: str | None
    first_name: str | None
    call_chat_id: int | None = None
    call_message_id: int | None = None
    call_thread_id: int | None = None


class ModerationService:
    def __init__(self, bot: Bot, session: AsyncSession):
        self.bot = bot
        self.session = session

    # ── служебное ────────────────────────────────────────────────────────
    async def _send(self, chat_id: int, text: str) -> None:
        try:
            await self.bot.send_message(chat_id=chat_id, text=text)
        except Exception as e:  # как `catch {}` в оригинале: уведомления не критичны
            log.debug("send_message to %s failed: %s", chat_id, e)

    async def _notify_all(
        self,
        chat_id: int,
        target_id: int | None,
        initiator_id: int | None,
        public_text: str,
        target_pm: str,
        initiator_pm: str,
        log_text: str,
    ) -> None:
        await self._send(chat_id, public_text)
        if target_id:
            await self._send(target_id, target_pm)
        if initiator_id and initiator_id != target_id:
            await self._send(initiator_id, initiator_pm)
        settings = await get_settings(self.session, chat_id)
        if settings and settings.log_channel_id:
            await self._send(settings.log_channel_id, log_text)

    @staticmethod
    def _log_footer(ti: TargetInfo) -> str:
        link = build_message_link(ti.call_chat_id, ti.call_message_id, ti.call_thread_id)
        if not link:
            return ""
        return f'\nИсточник: <a href="{link}">Сообщение вызова</a>'

    async def _admin_display(self, chat_id: int, admin_id: int) -> str:
        known = await get_known_user(self.session, chat_id, admin_id)
        return fmt_user(admin_id, known.username if known else None, known.first_name if known else None)

    @staticmethod
    def _u(target_id: int, ti: TargetInfo) -> str:
        return fmt_user(target_id, ti.username, ti.first_name)

    # ── варны ────────────────────────────────────────────────────────────
    async def warn(self, chat_id, target_id, admin_id, reason, duration, source, ti: TargetInfo) -> str:
        settings = await get_settings(self.session, chat_id)
        dur = duration or settings.default_warn_time
        until = add_seconds(now_utc(), dur)
        r = esc(reason)

        await add_warn(self.session, chat_id, target_id, admin_id, reason, until)
        await add_mod_log(self.session, chat_id, admin_id, target_id, "warn", reason, dur, source)

        active = await get_active_warns(self.session, chat_id, target_id)
        limit = settings.warn_limit

        public_text = (
            f"[!] {self._u(target_id, ti)} получил предупреждение\n"
            f"Причина: {r}\nСрок: {humanize_time(dur)}\nВарнов: {len(active)}/{limit}"
        )
        log_msg = (
            "[WARN]\n"
            f"Админ: {await self._admin_display(chat_id, admin_id)}\n"
            f"Нарушитель: {self._u(target_id, ti)}\n"
            f"Причина: {r}\n"
            f"Срок: {humanize_time(dur)}\n"
            f"Источник: {source}" + self._log_footer(ti)
        )

        if len(active) >= limit:
            auto = settings.auto_mute_duration
            auto_until = normalize_until(auto)
            try:
                await self.bot.restrict_chat_member(
                    chat_id=chat_id,
                    user_id=target_id,
                    permissions=MUTE_PERMISSIONS,
                    until_date=int(auto_until.timestamp()),
                )
            except Exception as e:
                log.debug("auto-mute failed: %s", e)
            await add_punishment(self.session, chat_id, target_id, admin_id, "mute", "Авто-мут за варны", auto_until)
            await add_mod_log(
                self.session, chat_id, admin_id, target_id, "auto_mute", f"Лимит варнов ({limit})", auto, source
            )
            public_text += f"\n\n[MUTE] Достигнут лимит - авто-мут на {humanize_time(auto)}"

        await self._notify_all(
            chat_id,
            target_id,
            admin_id,
            public_text,
            f"Вам выдан варн\nПричина: {r}\nСрок: {humanize_time(dur)}",
            f"Вы выдали варн юзеру {self._u(target_id, ti)}\nПричина: {r}\nСрок: {humanize_time(dur)}",
            log_msg,
        )
        return f"Варн выдан ({len(active)}/{limit})"

    async def unwarn(self, chat_id, target_id, admin_id, source, ti: TargetInfo) -> str:
        removed = await remove_last_warn(self.session, chat_id, target_id)
        if not removed:
            return "Активных варнов нет"
        await add_mod_log(self.session, chat_id, admin_id, target_id, "unwarn", None, None, source)

        log_msg = (
            "[UNWARN]\n"
            f"Админ: {await self._admin_display(chat_id, admin_id)}\n"
            f"Юзер: {self._u(target_id, ti)}" + self._log_footer(ti)
        )
        await self._notify_all(
            chat_id,
            target_id,
            admin_id,
            f"[OK] С {self._u(target_id, ti)} снято одно предупреждение",
            "С вас снято одно предупреждение",
            f"Вы сняли последний варн с {self._u(target_id, ti)}",
            log_msg,
        )
        return "Одно предупреждение снято"

    async def warns_list(self, chat_id, target_id) -> str:
        items = await get_active_warns(self.session, chat_id, target_id)
        if not items:
            return "Активных варнов нет"
        lines = ["[WARNS] Активные варны"]
        now = now_utc()
        for w in items:
            left = ""
            if w.until:
                secs = max(0, int((w.until - now).total_seconds()))
                left = f" (осталось {humanize_time(secs)})"
            lines.append(f"#{w.id} {esc(w.reason)}{left}")
        return "\n".join(lines)

    # ── мут ──────────────────────────────────────────────────────────────
    async def mute(self, chat_id, target_id, admin_id, reason, duration, source, ti: TargetInfo) -> str:
        settings = await get_settings(self.session, chat_id)
        dur = duration or settings.default_mute_time
        until = normalize_until(dur)
        r = esc(reason)

        try:
            await self.bot.restrict_chat_member(
                chat_id=chat_id,
                user_id=target_id,
                permissions=MUTE_PERMISSIONS,
                until_date=int(until.timestamp()),
            )
        except Exception:
            return "Не удалось замутить (нет прав?)"

        await add_punishment(self.session, chat_id, target_id, admin_id, "mute", reason, until)
        await add_mod_log(self.session, chat_id, admin_id, target_id, "mute", reason, dur, source)

        log_msg = (
            "[MUTE]\n"
            f"Админ: {await self._admin_display(chat_id, admin_id)}\n"
            f"Юзер: {self._u(target_id, ti)}\n"
            f"Причина: {r}\n"
            f"Срок: {humanize_time(dur)}" + self._log_footer(ti)
        )
        await self._notify_all(
            chat_id,
            target_id,
            admin_id,
            f"[MUTE] {self._u(target_id, ti)} замучен на {humanize_time(dur)}\nПричина: {r}",
            f"Вы замучены на {humanize_time(dur)}\nПричина: {r}",
            f"Вы замутили {self._u(target_id, ti)} на {humanize_time(dur)}\nПричина: {r}",
            log_msg,
        )
        return f"Мут на {humanize_time(dur)}"

    async def unmute(self, chat_id, target_id, admin_id, source, ti: TargetInfo) -> str:
        try:
            await self.bot.restrict_chat_member(chat_id=chat_id, user_id=target_id, permissions=FULL_PERMISSIONS)
        except Exception as e:
            log.debug("unmute restrict failed: %s", e)
        await clear_punishments(self.session, chat_id, target_id, "mute")
        await add_mod_log(self.session, chat_id, admin_id, target_id, "unmute", None, None, source)

        log_msg = (
            "[UNMUTE]\n"
            f"Админ: {await self._admin_display(chat_id, admin_id)}\n"
            f"Юзер: {self._u(target_id, ti)}" + self._log_footer(ti)
        )
        await self._notify_all(
            chat_id,
            target_id,
            admin_id,
            f"[UNMUTE] {self._u(target_id, ti)} размучен",
            "Вы размучены",
            f"Вы сняли мут с {self._u(target_id, ti)}",
            log_msg,
        )
        return "Мут снят"

    # ── кик / бан ────────────────────────────────────────────────────────
    async def kick(self, chat_id, target_id, admin_id, reason, source, ti: TargetInfo) -> str:
        r = esc(reason)
        try:
            await self.bot.ban_chat_member(chat_id=chat_id, user_id=target_id)
            await self.bot.unban_chat_member(chat_id=chat_id, user_id=target_id, only_if_banned=True)
        except Exception:
            return "Не удалось кикнуть"
        await add_punishment(self.session, chat_id, target_id, admin_id, "kick", reason, None)
        await add_mod_log(self.session, chat_id, admin_id, target_id, "kick", reason, None, source)

        log_msg = (
            "[KICK]\n"
            f"Админ: {await self._admin_display(chat_id, admin_id)}\n"
            f"Юзер: {self._u(target_id, ti)}\n"
            f"Причина: {r}" + self._log_footer(ti)
        )
        await self._notify_all(
            chat_id,
            target_id,
            admin_id,
            f"[KICK] {self._u(target_id, ti)} кикнут\nПричина: {r}",
            f"Вы кикнуты из чата\nПричина: {r}",
            f"Вы кикнули {self._u(target_id, ti)}\nПричина: {r}",
            log_msg,
        )
        return "Кикнут"

    async def ban(self, chat_id, target_id, admin_id, reason, duration, source, ti: TargetInfo) -> str:
        until = normalize_until(duration) if duration else None
        kwargs = {"until_date": int(until.timestamp())} if until else {}
        r = esc(reason)

        try:
            await self.bot.ban_chat_member(chat_id=chat_id, user_id=target_id, **kwargs)
        except Exception:
            return "Не удалось забанить"

        await add_punishment(self.session, chat_id, target_id, admin_id, "ban", reason, until)
        await add_mod_log(self.session, chat_id, admin_id, target_id, "ban", reason, duration, source)

        log_msg = (
            "[BAN]\n"
            f"Админ: {await self._admin_display(chat_id, admin_id)}\n"
            f"Юзер: {self._u(target_id, ti)}\n"
            f"Причина: {r}\n"
            f"Срок: {humanize_time(duration)}" + self._log_footer(ti)
        )
        await self._notify_all(
            chat_id,
            target_id,
            admin_id,
            f"[BAN] {self._u(target_id, ti)} забанен ({humanize_time(duration)})\nПричина: {r}",
            f"Вы забанены ({humanize_time(duration)})\nПричина: {r}",
            f"Вы забанили {self._u(target_id, ti)} ({humanize_time(duration)})\nПричина: {r}",
            log_msg,
        )
        return f"Бан ({humanize_time(duration)})"

    async def unban(self, chat_id, target_id, admin_id, source, ti: TargetInfo) -> str:
        try:
            # only_if_banned: не выкинуть из чата того, кто просто состоит в нём
            await self.bot.unban_chat_member(chat_id=chat_id, user_id=target_id, only_if_banned=True)
        except Exception:
            return "Не удалось разбанить"
        await clear_punishments(self.session, chat_id, target_id, "ban")
        await add_mod_log(self.session, chat_id, admin_id, target_id, "unban", None, None, source)

        log_msg = (
            "[UNBAN]\n"
            f"Админ: {await self._admin_display(chat_id, admin_id)}\n"
            f"Юзер: {self._u(target_id, ti)}" + self._log_footer(ti)
        )
        await self._notify_all(
            chat_id,
            target_id,
            admin_id,
            f"[OK] {self._u(target_id, ti)} разбанен",
            "Вы разбанены",
            f"Вы разбанили {self._u(target_id, ti)}",
            log_msg,
        )
        return "Разбанен"
