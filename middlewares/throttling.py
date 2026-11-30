from __future__ import annotations

import time
from collections import defaultdict, deque
from typing import Any, Awaitable, Callable

from aiogram import BaseMiddleware
from aiogram.types import Message


class ThrottlingMiddleware(BaseMiddleware):
    """Мягкий антиспам: не более `limit` команд за `period` секунд от пользователя.

    Лишние команды молча игнорируются. Владелец не ограничивается.
    Обычные (не командные) сообщения не затрагиваются.
    """

    def __init__(self, limit: int, period: int, owner_id: int):
        self.limit = limit
        self.period = period
        self.owner_id = owner_id
        self._hits: dict[int, deque[float]] = defaultdict(deque)
        self._last_gc = time.monotonic()

    async def __call__(
        self,
        handler: Callable[[Message, dict[str, Any]], Awaitable[Any]],
        event: Message,
        data: dict[str, Any],
    ) -> Any:
        if self.limit <= 0 or not event.from_user or not event.text or not event.text.startswith("/"):
            return await handler(event, data)

        uid = event.from_user.id
        if self.owner_id and uid == self.owner_id:
            return await handler(event, data)

        now = time.monotonic()
        hits = self._hits[uid]
        while hits and now - hits[0] > self.period:
            hits.popleft()
        if len(hits) >= self.limit:
            return None
        hits.append(now)

        if now - self._last_gc > 300:  # редкая уборка неактивных пользователей
            self._last_gc = now
            for key in [k for k, v in self._hits.items() if not v or now - v[-1] > self.period]:
                self._hits.pop(key, None)

        return await handler(event, data)
