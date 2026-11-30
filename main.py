"""Точка входа: long polling."""
from __future__ import annotations

import asyncio
import contextlib
import logging

from bot import create_bot, create_dispatcher
from config import load_config
from db.session import create_engine, create_session_factory, init_db
from services.cleanup import cleanup_loop
from services.utils import set_timezone


async def main() -> None:
    config = load_config()
    logging.basicConfig(
        level=getattr(logging, config.log_level, logging.INFO),
        format="%(asctime)s %(levelname)s %(name)s: %(message)s",
    )
    set_timezone(config.timezone)

    engine = create_engine(config.database_url)
    await init_db(engine)
    session_factory = create_session_factory(engine)

    bot = create_bot(config)
    dp = create_dispatcher(config, session_factory)

    cleanup_task = asyncio.create_task(cleanup_loop(session_factory, config.cleanup_interval))
    try:
        # Webhook не нужен; на случай, если он был выставлен раньше
        await bot.delete_webhook(drop_pending_updates=False)
        me = await bot.get_me()
        logging.getLogger(__name__).info("Started as @%s (id=%s)", me.username, me.id)
        # allowed_updates определяются по зарегистрированным хендлерам (включая chat_member)
        await dp.start_polling(bot, allowed_updates=dp.resolve_used_update_types())
    finally:
        cleanup_task.cancel()
        with contextlib.suppress(asyncio.CancelledError):
            await cleanup_task
        await bot.session.close()
        await engine.dispose()


if __name__ == "__main__":
    with contextlib.suppress(KeyboardInterrupt):
        asyncio.run(main())
