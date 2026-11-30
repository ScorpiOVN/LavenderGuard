"""Фабрики Bot и Dispatcher."""
from __future__ import annotations

import logging

from aiogram import Bot, Dispatcher
from aiogram.client.default import DefaultBotProperties
from aiogram.enums import ParseMode
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from config import Config
from handlers import register_routers
from middlewares.db import DbSessionMiddleware
from middlewares.remember_user import RememberUserMiddleware
from middlewares.throttling import ThrottlingMiddleware

log = logging.getLogger(__name__)


def create_bot(config: Config) -> Bot:
    # В оригинале почти все сообщения шли с parse_mode=HTML
    return Bot(token=config.bot_token, default=DefaultBotProperties(parse_mode=ParseMode.HTML))


def create_dispatcher(config: Config, session_factory: async_sessionmaker[AsyncSession]) -> Dispatcher:
    dp = Dispatcher()
    dp["config"] = config

    # Порядок: сессия БД на каждый апдейт -> антиспам -> запоминание пользователей
    dp.update.outer_middleware(DbSessionMiddleware(session_factory))
    dp.message.outer_middleware(ThrottlingMiddleware(config.throttle_limit, config.throttle_period, config.owner_id))
    dp.message.outer_middleware(RememberUserMiddleware())

    register_routers(dp)

    @dp.errors()
    async def on_error(event) -> bool:
        log.exception("Unhandled error in update handler", exc_info=event.exception)
        return True

    return dp
