"""Async SQLAlchemy engine, session factory, and FastAPI database dependency.

ORM models and the shared declarative ``Base`` live in ``app.db``; this module
only owns the runtime engine and request-scoped session plumbing.
"""

from __future__ import annotations

from collections.abc import AsyncIterator

from sqlalchemy.ext.asyncio import (
    AsyncEngine,
    AsyncSession,
    async_sessionmaker,
    create_async_engine,
)

from app.core.config import get_settings

settings = get_settings()

engine: AsyncEngine = create_async_engine(
    str(settings.database_url),
    echo=settings.db_echo,
    pool_pre_ping=True,
    pool_recycle=1800,
    connect_args=settings.database_connect_args(),
)

async_session_factory: async_sessionmaker[AsyncSession] = async_sessionmaker(
    bind=engine,
    class_=AsyncSession,
    expire_on_commit=False,
    autoflush=False,
)


async def get_db() -> AsyncIterator[AsyncSession]:
    """Yield a request-scoped session and roll back on unhandled errors.

    Commits are intentionally left to the calling endpoint or service so that
    transaction boundaries stay explicit.
    """
    async with async_session_factory() as session:
        try:
            yield session
        except Exception:
            await session.rollback()
            raise


async def dispose_engine() -> None:
    """Close all pooled connections; called from the FastAPI lifespan."""
    await engine.dispose()
