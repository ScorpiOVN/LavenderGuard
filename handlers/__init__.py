from aiogram import Dispatcher

from handlers import admins, common, members, moderation, owner, settings, stats


def register_routers(dp: Dispatcher) -> None:
    # Порядок важен: сначала команды без проверки привязки группы
    dp.include_router(owner.router)
    dp.include_router(settings.bind_router)
    dp.include_router(members.router)
    # Остальные команды проходят через CommandGateMiddleware
    dp.include_router(common.router)
    dp.include_router(moderation.router)
    dp.include_router(admins.router)
    dp.include_router(settings.router)
    dp.include_router(stats.router)
