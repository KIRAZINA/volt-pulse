"""Alembic environment configured for async SQLAlchemy and application settings."""

from __future__ import annotations

import asyncio
from typing import Any

from alembic import context
from sqlalchemy import MetaData, pool
from sqlalchemy.engine import Connection
from sqlalchemy.ext.asyncio import async_engine_from_config

from app.core.config import get_settings
from app.core.logging import configure_logging
from app.db import Base

config = context.config

settings = get_settings()
configure_logging(settings.log_level)
# ConfigParser interpolates '%' characters, so escape any that appear in the URL.
config.set_main_option("sqlalchemy.url", str(settings.database_url).replace("%", "%%"))

# ``app.db`` exports Base together with every ORM model, so importing Base here
# registers all tables on Base.metadata before autogenerate or migration runs.
target_metadata: MetaData = Base.metadata


def run_migrations_offline() -> None:
    """Run migrations in offline mode, emitting SQL without connecting."""
    context.configure(
        url=config.get_main_option("sqlalchemy.url"),
        target_metadata=target_metadata,
        literal_binds=True,
        dialect_opts={"paramstyle": "named"},
        compare_type=True,
    )
    with context.begin_transaction():
        context.run_migrations()


def do_run_migrations(connection: Connection) -> None:
    """Configure Alembic on the synchronous connection proxy and run migrations."""
    context.configure(
        connection=connection,
        target_metadata=target_metadata,
        compare_type=True,
    )
    with context.begin_transaction():
        context.run_migrations()


async def run_async_migrations() -> None:
    """Create a dedicated async engine and run migrations through run_sync."""
    section: dict[str, Any] = config.get_section(config.config_ini_section, {})
    connectable = async_engine_from_config(
        section,
        prefix="sqlalchemy.",
        poolclass=pool.NullPool,
        connect_args=settings.database_connect_args(),
    )
    async with connectable.connect() as connection:
        await connection.run_sync(do_run_migrations)
    await connectable.dispose()


def run_migrations_online() -> None:
    """Run migrations in online mode."""
    asyncio.run(run_async_migrations())


if context.is_offline_mode():
    run_migrations_offline()
else:
    run_migrations_online()
