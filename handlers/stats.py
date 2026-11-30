"""/stats /logs (senior+)."""
from __future__ import annotations

from aiogram import Bot, Router
from aiogram.filters import Command
from aiogram.types import Message
from sqlalchemy.ext.asyncio import AsyncSession

from db.repositories.modlogs import STAT_PERIODS, get_mod_logs, get_stats_by_admin
from db.repositories.users import get_user_display
from middlewares.command_gate import CommandGateMiddleware
from services.context import CommandContext, real_reply, resolve_target
from services.permissions import rank_at_least
from services.utils import clip, esc, fmt_dt, parse_int

router = Router(name="stats")
router.message.middleware(CommandGateMiddleware())

ACTION_LABELS = {
    "warn": "варнов", "unwarn": "снятий варнов", "mute": "мутов", "unmute": "размутов",
    "auto_mute": "авто-мутов", "kick": "киков", "ban": "банов", "unban": "разбанов", "clear": "чисток",
}
PERIOD_LABELS = {"24h": "за 24 часа", "7d": "за 7 дней", "30d": "за 30 дней", "all": "за всё время"}


def _action_lines(actions: dict[str, int]) -> list[str]:
    return [
        f"  - {ACTION_LABELS.get(act, esc(act))}: {cnt}"
        for act, cnt in actions.items()
        if act != "_total" and cnt
    ]


@router.message(Command("stats", ignore_case=True))
async def cmd_stats(message: Message, ctx: CommandContext, session: AsyncSession, bot: Bot) -> None:
    if not ctx.is_owner and not rank_at_least(ctx.actor_rank, "senior"):
        await message.answer("[X] Недостаточно прав")
        return

    target_id: int | None = None
    reply = real_reply(message)
    if ctx.args:
        resolved = await resolve_target(bot, session, message, ctx.args, ctx.chat_id)
        target_id = resolved.id if resolved else None
    elif reply is not None and reply.from_user:
        target_id = reply.from_user.id

    stats = await get_stats_by_admin(session, ctx.chat_id)

    if target_id:
        name = await get_user_display(session, ctx.chat_id, target_id)
        lines = [f"[STATS] Статистика по {name}"]
        any_data = False
        for key in STAT_PERIODS:
            a = stats.get(key, {}).get(target_id)
            if not a:
                continue
            any_data = True
            lines.append(f"\n<b>{PERIOD_LABELS[key]}:</b> всего действий: {a['_total']}")
            lines.extend(_action_lines(a))
        if not any_data:
            await message.answer(f"[STATS] У {name} нет действий за выбранные периоды")
            return
        await message.answer(clip("\n".join(lines)))
        return

    lines = ["[STATS] Статистика по администраторам"]
    for key in STAT_PERIODS:
        per_admin = stats.get(key, {})
        if not per_admin:
            continue
        lines.append(f"\n<b>{PERIOD_LABELS[key]}:</b>")
        for admin_id, actions in sorted(per_admin.items(), key=lambda kv: kv[1]["_total"], reverse=True):
            name = await get_user_display(session, ctx.chat_id, admin_id)
            lines.append(f"\n{name} - всего действий: {actions['_total']}")
            lines.extend(_action_lines(actions))
    if len(lines) == 1:
        await message.answer("[STATS] Пока нет данных модерации")
        return
    await message.answer(clip("\n".join(lines)))


@router.message(Command("logs", ignore_case=True))
async def cmd_logs(message: Message, ctx: CommandContext, session: AsyncSession) -> None:
    if not ctx.is_owner and not rank_at_least(ctx.actor_rank, "senior"):
        await message.answer("[X] Недостаточно прав")
        return
    n = max(1, min(50, parse_int(ctx.args) or 10))
    logs = await get_mod_logs(session, ctx.chat_id, n)
    if not logs:
        await message.answer("Записей нет")
        return
    lines = [f"[LOGS] Последние {len(logs)} действий:"]
    for entry in logs:
        target = entry.target_id if entry.target_id is not None else "-"
        reason = esc(entry.reason) if entry.reason else "-"
        lines.append(
            f"- [{fmt_dt(entry.created_at)}] <code>{entry.admin_id}</code> -> <code>{target}</code> "
            f"{entry.action} ({reason}) [{entry.source}]"
        )
    await message.answer(clip("\n".join(lines)))
