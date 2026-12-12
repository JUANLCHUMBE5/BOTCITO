"""Storage connection mixin: init, SQLite/PostgreSQL pools y helpers de acceso."""

from __future__ import annotations

from contextlib import closing, contextmanager
import re
import sqlite3
import threading
from typing import Any

try:
    import psycopg2
    from psycopg2.extensions import ISOLATION_LEVEL_AUTOCOMMIT
    from psycopg2.extras import RealDictCursor
    from psycopg2.pool import ThreadedConnectionPool
except ImportError:
    psycopg2 = None
    RealDictCursor = None
    ThreadedConnectionPool = None

from backend.storage.db_schema import init_database_schema


class StorageConnectionMixin:
    _pool_init_lock = threading.Lock()

    def init_db(self) -> None:
        pass

    def _initialize(self) -> None:
        if self.db_config and self.db_config.engine == "postgres" and psycopg2 is None:
            if not self.db_config.fallback_to_sqlite:
                raise RuntimeError(
                    "PostgreSQL está configurado pero psycopg2 no está instalado."
                )
            self.logger.warning("psycopg2 no está instalado; usando SQLite por configuración.")

        if self.db_config and self.db_config.engine == "postgres" and psycopg2 is not None:
            try:
                self._init_postgres()
                self.is_postgres = True
                self.logger.info(
                    "Conexión a PostgreSQL EXITOSA (Host: %s:%d | DB: %s). Datos visibles en pgAdmin.",
                    self.db_config.host,
                    self.db_config.port,
                    self.db_config.database,
                )
                return
            except Exception as exc:
                if not self.db_config.fallback_to_sqlite:
                    raise RuntimeError(
                        f"No se pudo conectar a PostgreSQL: {exc}"
                    ) from exc
                self.logger.warning(
                    "No se pudo conectar a PostgreSQL (%s). Usando fallback local SQLite en %s.",
                    exc,
                    self.db_path,
                )

        # Fallback a SQLite
        self.is_postgres = False
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        with closing(self._connect_sqlite()) as conn:
            init_database_schema(conn, is_postgres=False)

    def _init_postgres(self) -> None:
        assert self.db_config is not None
        if not re.fullmatch(r"[A-Za-z_][A-Za-z0-9_]*", self.db_config.database):
            raise ValueError("Nombre de base PostgreSQL inválido")
        # Intentar conectar a la base de datos objetivo o crearla
        try:
            conn = psycopg2.connect(
                host=self.db_config.host,
                port=self.db_config.port,
                user=self.db_config.user,
                password=self.db_config.password,
                dbname=self.db_config.database,
                connect_timeout=3,
            )
        except Exception:
            # Conectar a la base default 'postgres' para crear la BD 'trading_bot'
            admin_conn = psycopg2.connect(
                host=self.db_config.host,
                port=self.db_config.port,
                user=self.db_config.user,
                password=self.db_config.password,
                dbname="postgres",
                connect_timeout=3,
            )
            admin_conn.set_isolation_level(ISOLATION_LEVEL_AUTOCOMMIT)
            cur = admin_conn.cursor()
            cur.execute(f"SELECT 1 FROM pg_database WHERE datname = '{self.db_config.database}'")
            if not cur.fetchone():
                cur.execute(f"CREATE DATABASE {self.db_config.database}")
            admin_conn.close()

            conn = psycopg2.connect(
                host=self.db_config.host,
                port=self.db_config.port,
                user=self.db_config.user,
                password=self.db_config.password,
                dbname=self.db_config.database,
                connect_timeout=3,
            )

        init_database_schema(conn, is_postgres=True)
        conn.close()

    def _connect_sqlite(self) -> sqlite3.Connection:
        conn = sqlite3.connect(self.db_path, timeout=15, check_same_thread=False)
        conn.row_factory = sqlite3.Row
        conn.execute("PRAGMA busy_timeout = 15000")
        conn.execute("PRAGMA journal_mode = WAL")
        conn.execute("PRAGMA foreign_keys = ON")
        return conn

    def _get_pg_pool(self) -> Any:
        if self._pg_pool is not None:
            return self._pg_pool
        with self._pool_init_lock:
            if self._pg_pool is None and ThreadedConnectionPool is not None and self.db_config is not None:
                self._pg_pool = ThreadedConnectionPool(
                    minconn=4,
                    maxconn=25,
                    host=self.db_config.host,
                    port=self.db_config.port,
                    user=self.db_config.user,
                    password=self.db_config.password,
                    dbname=self.db_config.database,
                )
        return self._pg_pool

    @contextmanager
    def _pg_conn(self) -> Any:
        pool = self._get_pg_pool()
        if pool is not None:
            conn = pool.getconn()
            broken = False
            try:
                yield conn
            except Exception:
                broken = getattr(conn, "closed", 0) != 0
                try:
                    if not broken:
                        conn.rollback()
                except Exception:
                    broken = True
                raise
            finally:
                pool.putconn(conn, close=broken)
        else:
            conn = self._connect_pg()
            try:
                yield conn
            finally:
                conn.close()

    def _connect_pg(self) -> Any:
        assert self.db_config is not None
        conn = psycopg2.connect(
            host=self.db_config.host,
            port=self.db_config.port,
            user=self.db_config.user,
            password=self.db_config.password,
            dbname=self.db_config.database,
        )
        return conn

    def _execute_write(self, sql: str, params: tuple = ()) -> None:
        if self.is_postgres:
            pg_sql = sql.replace("?", "%s")
            with self._pg_conn() as conn:
                with conn.cursor() as cur:
                    cur.execute(pg_sql, params)
                conn.commit()
        else:
            with closing(self._connect_sqlite()) as conn:
                conn.execute(sql, params)
                conn.commit()

    def _fetchone(self, sql: str, params: tuple = ()) -> Any:
        if self.is_postgres:
            pg_sql = sql.replace("?", "%s")
            with self._pg_conn() as conn:
                with conn.cursor(cursor_factory=RealDictCursor) as cur:
                    cur.execute(pg_sql, params)
                    return cur.fetchone()
        else:
            with closing(self._connect_sqlite()) as conn:
                return conn.execute(sql, params).fetchone()

    def _fetchall(self, sql: str, params: tuple = ()) -> list[Any]:
        if self.is_postgres:
            pg_sql = sql.replace("?", "%s")
            with self._pg_conn() as conn:
                with conn.cursor(cursor_factory=RealDictCursor) as cur:
                    cur.execute(pg_sql, params)
                    return cur.fetchall()
        else:
            with closing(self._connect_sqlite()) as conn:
                return conn.execute(sql, params).fetchall()
