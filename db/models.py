"""SQLAlchemy 2.0 модели - эквивалент tgcloud/schema.js.

Отличия от оригинала (SQLite):
- все Telegram-ID и длительности - BigInteger (ID вида -100... не влезают в int32);
- у admins и known_users есть настоящий составной PK (в оригинале был лишь
  неуникальный индекс, из-за чего возможны дубли);
- время хранится как timestamptz, а не unix-секунды;
- таблица bot_config (deprecated) не переносится: владелец берётся из OWNER_ID.
"""
from __future__ import annotations

from datetime import datetime

from sqlalchemy import BigInteger, Index, Integer, Text
from sqlalchemy.orm import Mapped, mapped_column

from db.base import Base, UTCDateTime


class Settings(Base):
    __tablename__ = "settings"

    chat_id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=False)
    chat_title: Mapped[str | None] = mapped_column(Text)
    owner_id: Mapped[int | None] = mapped_column(BigInteger)
    log_channel_id: Mapped[int | None] = mapped_column(BigInteger)
    warn_limit: Mapped[int | None] = mapped_column(BigInteger, default=3, server_default="3")
    auto_mute_duration: Mapped[int | None] = mapped_column(BigInteger, default=3600, server_default="3600")
    default_warn_time: Mapped[int | None] = mapped_column(BigInteger, default=604800, server_default="604800")
    default_mute_time: Mapped[int | None] = mapped_column(BigInteger, default=3600, server_default="3600")
    rules_text: Mapped[str | None] = mapped_column(Text)


class Admin(Base):
    __tablename__ = "admins"
    __table_args__ = (Index("idx_admins_user_chat", "user_id", "chat_id"),)

    user_id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=False)
    chat_id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=False)
    rank: Mapped[str] = mapped_column(Text, nullable=False)
    added_by: Mapped[int | None] = mapped_column(BigInteger)
    added_at: Mapped[datetime | None] = mapped_column(UTCDateTime)


class Warn(Base):
    __tablename__ = "warns"
    __table_args__ = (Index("idx_warns_user", "chat_id", "user_id"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    chat_id: Mapped[int] = mapped_column(BigInteger, nullable=False)
    user_id: Mapped[int] = mapped_column(BigInteger, nullable=False)
    admin_id: Mapped[int] = mapped_column(BigInteger, nullable=False)
    reason: Mapped[str | None] = mapped_column(Text)
    until: Mapped[datetime | None] = mapped_column(UTCDateTime)
    created_at: Mapped[datetime | None] = mapped_column(UTCDateTime)


class Punishment(Base):
    __tablename__ = "punishments"
    __table_args__ = (Index("idx_punish_user", "chat_id", "user_id"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    chat_id: Mapped[int] = mapped_column(BigInteger, nullable=False)
    user_id: Mapped[int] = mapped_column(BigInteger, nullable=False)
    admin_id: Mapped[int] = mapped_column(BigInteger, nullable=False)
    type: Mapped[str] = mapped_column(Text, nullable=False)  # mute | ban | kick
    reason: Mapped[str | None] = mapped_column(Text)
    until: Mapped[datetime | None] = mapped_column(UTCDateTime)
    created_at: Mapped[datetime | None] = mapped_column(UTCDateTime)


class ModLog(Base):
    __tablename__ = "mod_logs"
    __table_args__ = (Index("idx_logs_chat", "chat_id"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    chat_id: Mapped[int] = mapped_column(BigInteger, nullable=False)
    admin_id: Mapped[int] = mapped_column(BigInteger, nullable=False)
    target_id: Mapped[int | None] = mapped_column(BigInteger)
    action: Mapped[str] = mapped_column(Text, nullable=False)
    reason: Mapped[str | None] = mapped_column(Text)
    duration: Mapped[int | None] = mapped_column(BigInteger)
    source: Mapped[str | None] = mapped_column(Text)  # group | pm
    created_at: Mapped[datetime | None] = mapped_column(UTCDateTime)


class KnownUser(Base):
    __tablename__ = "known_users"
    __table_args__ = (Index("idx_known_user_chat", "user_id", "chat_id"),)

    user_id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=False)
    chat_id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=False)
    username: Mapped[str | None] = mapped_column(Text)
    first_name: Mapped[str | None] = mapped_column(Text)
    last_seen: Mapped[datetime | None] = mapped_column(UTCDateTime)


ALL_MODELS = (Settings, Admin, Warn, Punishment, ModLog, KnownUser)
