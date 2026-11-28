"""Database connection and pooling lifecycle management."""
from __future__ import annotations
import logging
from contextlib import contextmanager
from typing import Generator, Any
from app.core.config import settings

log = logging.getLogger("uvicorn.error")

_pool = None


def configured() -> bool:
    """Returns True if DATABASE_URL is non-empty."""
    return settings.has_database


def init_db_pool() -> Any:
    """Initializes connection pool if psycopg_pool is installed."""
    global _pool
    if not settings.has_database:
        return None
    try:
        from psycopg_pool import ConnectionPool
        from psycopg.rows import dict_row

        _pool = ConnectionPool(
            conninfo=settings.database_url,
            min_size=settings.db_pool_min_size,
            max_size=settings.db_pool_max_size,
            timeout=float(settings.db_connect_timeout),
            kwargs={
                "row_factory": dict_row,
                "options": f"-c statement_timeout={settings.db_statement_timeout_ms}",
            },
        )
        log.info(
            "Initialized PostgreSQL connection pool (min=%d, max=%d)",
            settings.db_pool_min_size,
            settings.db_pool_max_size,
        )
        return _pool
    except ImportError:
        log.info("psycopg_pool not installed; fallback to direct connection management.")
        return None
    except Exception as e:
        log.warning("Could not initialize connection pool: %s", type(e).__name__)
        return None


def close_db_pool() -> None:
    """Gracefully closes all pooled database connections."""
    global _pool
    if _pool is not None:
        try:
            _pool.close()
            log.info("Closed PostgreSQL connection pool.")
        except Exception as e:
            log.warning("Error closing connection pool: %s", e)
        finally:
            _pool = None


@contextmanager
def get_connection() -> Generator[Any, None, None]:
    """Yields a database connection in READ ONLY mode with transaction-local query timeout."""
    global _pool
    if not settings.has_database:
        raise RuntimeError("DATABASE_URL is not configured")

    timeout_ms = max(100, int(settings.db_statement_timeout_ms))

    if _pool is not None:
        with _pool.connection() as conn:
            with conn.cursor() as cur:
                cur.execute("SET TRANSACTION READ ONLY")
                cur.execute(f"SET LOCAL statement_timeout = {timeout_ms}")
            yield conn
    else:
        # Fallback to direct psycopg connection if pool is not active
        import psycopg
        from psycopg.rows import dict_row

        conn = psycopg.connect(
            settings.database_url,
            connect_timeout=settings.db_connect_timeout,
            row_factory=dict_row,
            options=f"-c statement_timeout={timeout_ms}",
        )
        try:
            with conn:
                with conn.cursor() as cur:
                    cur.execute("SET TRANSACTION READ ONLY")
                    cur.execute(f"SET LOCAL statement_timeout = {timeout_ms}")
                yield conn
        finally:
            conn.close()
