# Lavender - модерационный бот (aiogram 3)

Перенос бота с Telegram Serverless (JS) на Python 3.11+ / aiogram 3 / SQLAlchemy 2.0 async.
Работает через long polling, webhook не нужен.

## Запуск (Docker, PostgreSQL)

```bash
cp .env.example .env        # заполнить BOT_TOKEN, OWNER_ID, POSTGRES_PASSWORD
docker compose up -d --build
docker compose logs -f bot
```

Локально (без Docker): `pip install -r requirements.txt`, в `.env` указать `DATABASE_URL`
(для SQLite: `sqlite+aiosqlite:///data/lavender.db`), затем `python main.py`.
Таблицы создаются автоматически при старте.

Бот должен быть администратором группы (иначе не будет ни модерации, ни приветствий:
апдейты `chat_member` приходят только админу).

## Перенос данных со старого бота

1. В старом боте, в ЛС от владельца: `/dumpdb` -> сохранить присланный `lavender_dump_*.json`.
2. Поднять БД: `docker compose up -d db`.
3. Проверка без записи:
   ```bash
   docker compose run --rm -v "$PWD/dump.json:/tmp/dump.json:ro" bot \
     python -m scripts.migrate_from_dump /tmp/dump.json --dry-run
   ```
4. Импорт (добавьте `--wipe`, если в БД уже что-то есть):
   ```bash
   docker compose run --rm -v "$PWD/dump.json:/tmp/dump.json:ro" bot \
     python -m scripts.migrate_from_dump /tmp/dump.json
   ```
5. Запустить бота: `docker compose up -d bot`. Старого бота перед этим остановить/отключить,
   иначе два процесса будут отвечать на одни и те же команды.

## Структура

```
main.py, bot.py, config.py
handlers/      common, moderation, admins, settings, stats, owner, members
middlewares/   db (сессия на апдейт), throttling, remember_user, command_gate
services/      utils, permissions, context, moderation (бывший lib/actions.js), cleanup
db/            models.py, session.py, repositories/
scripts/       migrate_from_dump.py
keyboards/, states/   пусто: в исходнике нет кнопок и диалогов (FSM)
```

## Отличия от оригинала (намеренные)

- **Даты** в `/history`, `/whois`, `/logs`, `/mywarns` - единый формат `ДД.ММ.ГГГГ ЧЧ:ММ`
  (часовой пояс из `TIMEZONE`, по умолчанию UTC).
- **`/setrules`** сохраняет переносы строк (раньше схлопывались в пробелы).
- **HTML-экранирование** пользовательского текста (причины, имена, названия). Текст правил
  остаётся «как есть», чтобы админ мог использовать разметку; при ошибке разбора он
  показывается без разметки.
- **`known_users`** пополняется только пользователями привязанной группы.
- **Истёкшие варны** чистятся фоновой задачей (`CLEANUP_INTERVAL`), а не на каждое сообщение.
- **`OWNER_ID`** берётся из `.env` (раньше был константой в коде).
- **Антиспам**: `THROTTLE_LIMIT` команд за `THROTTLE_PERIOD` секунд, владелец исключён.
- **`/clear`**: работает только в группе (в ЛС старая версия удаляла случайные сообщения группы
  по ID из ЛС), не больше `CLEAR_MAX` сообщений за раз, пишется в журнал модерации
  (метка «чисток» в `/stats` раньше никогда не заполнялась).
- **`/unban`** и шаг разбана в `/kick` используют `only_if_banned`: не выкидывают из чата
  человека, который просто состоит в нём.
- Реплай на служебное сообщение корня топика форума не считается реплаем на пользователя.
- `/setgroup` и `/setlog` принимают реплай и на пересланное сообщение из канала/группы.
- Ответы бота в топиках форума остаются в том же топике.
- Длинные ответы (`/stats`, `/logs`, `/history`) обрезаются по границе строки, чтобы не ломать HTML.
- В БД ID и длительности - `BIGINT`; у `admins` и `known_users` настоящий составной PK.
- Таблица `bot_config` (deprecated) не переносится.
