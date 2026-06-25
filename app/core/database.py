import asyncpg
from contextlib import asynccontextmanager
from typing import AsyncGenerator, Optional

from sqlalchemy.ext.asyncio import (
    AsyncSession,
    create_async_engine,
    async_sessionmaker,
)
from sqlalchemy.pool import NullPool

from app.core.config import settings


class DatabaseManager:
    """
    Central database manager for:
    1. SQLAlchemy ORM operations
    2. Raw asyncpg queries
    """

    def __init__(self) -> None:
        # SQLAlchemy Engine
        self._engine = None

        # SQLAlchemy Session Factory
        self._session_factory: Optional[
            async_sessionmaker[AsyncSession]
        ] = None

        # AsyncPG Connection Pool
        self._pool: Optional[asyncpg.Pool] = None

        # Initialization Status
        self._initialized = False

    # =====================================================
    # INITIALIZE DATABASE CONNECTIONS
    # =====================================================
    async def initialize(self) -> None:
        """
        Creates:
        - SQLAlchemy Engine
        - Session Factory
        - AsyncPG Pool
        """

        try:
            if not settings.DATABASE_URL:
                raise ValueError(
                    "DATABASE_URL is missing from environment variables"
                )

            # -------------------------------------------------
            # SQLAlchemy Engine
            # -------------------------------------------------
            self._engine = create_async_engine(
                settings.DATABASE_URL,
                poolclass=NullPool,  # Disable SQLAlchemy pooling
                echo=settings.DEBUG,  # Show SQL queries in debug mode
            )

            # -------------------------------------------------
            # Session Factory
            # -------------------------------------------------
            self._session_factory = async_sessionmaker(
                bind=self._engine,
                class_=AsyncSession,
                expire_on_commit=False,
            )

            # -------------------------------------------------
            # AsyncPG Pool
            # Convert:
            # postgresql+asyncpg://
            # to
            # postgresql://
            # -------------------------------------------------
            pool_dsn = settings.DATABASE_URL.replace(
                "postgresql+asyncpg://",
                "postgresql://",
            )

            self._pool = await asyncpg.create_pool(
                dsn=pool_dsn,
                min_size=settings.DATABASE_POOL_MIN,
                max_size=settings.DATABASE_POOL_MAX,
                max_queries=50000,
                max_inactive_connection_lifetime=300,
            )

            self._initialized = True

            print("Database initialized successfully")

        except Exception as e:
            raise 

    # =====================================================
    # CLOSE DATABASE CONNECTIONS
    # =====================================================
    async def close(self) -> None:
        """
        Close:
        - SQLAlchemy Engine
        - AsyncPG Pool
        """

        if self._engine:
            await self._engine.dispose()

        if self._pool:
            await self._pool.close()

        self._initialized = False

        print("Database connections closed")

    # =====================================================
    # DATABASE HEALTH CHECK
    # =====================================================
    async def health_check(self) -> bool:
        """
        Returns True if database is reachable.
        """

        try:
            pool = await self.get_pool()

            async with pool.acquire() as conn:
                await conn.fetchval("SELECT 1")

            return True

        except Exception:
            return False

    # =====================================================
    # SQLALCHEMY SESSION
    # =====================================================
    @asynccontextmanager
    async def get_session(
        self,
    ) -> AsyncGenerator[AsyncSession, None]:
        """
        Provides database session.

        Example:
        async with db_manager.get_session() as session:
            ...
        """

        if not self._session_factory:
            raise RuntimeError(
                "Database not initialized. Call initialize() first."
            )

        async with self._session_factory() as session:
            try:
                yield session

                # Commit on success
                await session.commit()

            except Exception:
                # Rollback on error
                await session.rollback()
                raise

    # =====================================================
    # GET ASYNCPG POOL
    # =====================================================
    async def get_pool(self) -> asyncpg.Pool:
        """
        Returns AsyncPG connection pool.
        """

        if not self._pool:
            raise RuntimeError(
                "Database not initialized. Call initialize() first."
            )

        return self._pool

    # =====================================================
    # SELECT QUERIES
    # =====================================================
    async def execute_query(self, query: str, *args):
        """
        Execute SELECT query.

        Example:
        rows = await db_manager.execute_query(
            "SELECT * FROM users WHERE id = $1",
            user_id
        )
        """
        print("DB CALLED WITH TYPES:")
        for i, a in enumerate(args):
           print(i, type(a), a)

        pool = await self.get_pool()

        async with pool.acquire() as conn:
            return await conn.fetch(query, *args)

    # =====================================================
    # BULK INSERT / UPDATE
    # =====================================================
    async def executemany(
        self,
        query: str,
        values: list,
    ):
        """
        Execute bulk operations.

        Example:
        await db_manager.executemany(
            query,
            [
                (1, "John"),
                (2, "Jane")
            ]
        )
        """

        pool = await self.get_pool()

        async with pool.acquire() as conn:
            await conn.executemany(query, values)

    # =====================================================
    # INSERT / UPDATE / DELETE
    # =====================================================
    async def execute_command(
        self,
        command: str,
        *args,
    ):
        """
        Execute command queries.

        Example:
        await db_manager.execute_command(
            "DELETE FROM users WHERE id = $1",
            user_id
        )
        """

        pool = await self.get_pool()

        async with pool.acquire() as conn:
            return await conn.execute(command, *args)


# =====================================================
# GLOBAL DATABASE INSTANCE
# =====================================================
db_manager = DatabaseManager()


# =====================================================
# FASTAPI DEPENDENCY
# =====================================================
async def get_db_session() -> AsyncGenerator[AsyncSession, None]:
    """
    Dependency for SQLAlchemy session.

    Example:
    @router.get("/")
    async def get_users(
        db: AsyncSession = Depends(get_db_session)
    ):
        ...
    """

    async with db_manager.get_session() as session:
        yield session


# =====================================================
# FASTAPI DEPENDENCY
# =====================================================
async def get_db_pool() -> asyncpg.Pool:
    """
    Dependency for AsyncPG pool.

    Example:
    pool = Depends(get_db_pool)
    """

    return await db_manager.get_pool()