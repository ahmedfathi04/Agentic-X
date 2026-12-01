"""DuckDB connection lifecycle management and shared repository access helpers."""

from collections.abc import Generator, Sequence
from contextlib import contextmanager
from pathlib import Path
import threading
from typing import Any

import duckdb

from app.core.config import Settings, get_settings


class DatabaseError(Exception):
    """Base exception for database-layer errors."""


class DatabaseConnectionError(DatabaseError):
    """Raised when opening or verifying a DuckDB connection fails."""


class DatabaseConstraintError(DatabaseError):
    """Raised when a SQL PK, FK, NOT NULL, UNIQUE, or CHECK constraint is violated."""


class DatabaseExecutionError(DatabaseError):
    """Raised when executing a DuckDB SQL statement fails unexpectedly."""


class DuckDBManager:
    """Thread-safe lifecycle manager for a single embedded DuckDB instance.

    A single persistent connection is opened lazily and shared via per-operation
    ``cursor()`` / ``transaction()`` contexts to prevent unsafe concurrent writes
    across separate file handles.
    """

    def __init__(self, db_path: str | Path, *, read_only: bool = False) -> None:
        raw_path = str(db_path).strip()
        if not raw_path:
            raise DatabaseConnectionError("DuckDB path must not be empty.")

        self._is_in_memory = raw_path.lower() == ":memory:"
        if self._is_in_memory and read_only:
            raise DatabaseConnectionError("In-memory DuckDB cannot be opened in read-only mode.")

        self._db_path = ":memory:" if self._is_in_memory else str(Path(raw_path).resolve())
        self._read_only = read_only
        self._lock = threading.RLock()
        self._connection: duckdb.DuckDBPyConnection | None = None

    @property
    def db_path(self) -> str:
        """Return the normalized DuckDB target path or ':memory:'."""
        return self._db_path

    @property
    def read_only(self) -> bool:
        """Return True when configured in read-only mode."""
        return self._read_only

    @property
    def is_in_memory(self) -> bool:
        """Return True when backed by an in-memory DuckDB database."""
        return self._is_in_memory

    @property
    def is_open(self) -> bool:
        """Return True when the underlying DuckDB connection is open."""
        return self._connection is not None

    def open(self) -> duckdb.DuckDBPyConnection:
        """Open the managed DuckDB connection if not already open."""
        with self._lock:
            if self._connection is not None:
                return self._connection

            if not self._is_in_memory:
                file_path = Path(self._db_path)
                if self._read_only:
                    if not file_path.exists():
                        raise DatabaseConnectionError(
                            f"Read-only DuckDB database file does not exist: {file_path}"
                        )
                else:
                    try:
                        file_path.parent.mkdir(parents=True, exist_ok=True)
                    except OSError as exc:
                        raise DatabaseConnectionError(
                            f"Failed to create directory for DuckDB file '{file_path}': {exc}"
                        ) from exc

            try:
                conn = duckdb.connect(database=self._db_path, read_only=self._read_only)
                conn.execute("SET GLOBAL TimeZone = 'UTC'")
            except Exception as exc:
                raise DatabaseConnectionError(
                    f"Failed to open DuckDB connection at '{self._db_path}': {exc}"
                ) from exc

            self._connection = conn
            return self._connection

    def close(self) -> None:
        """Close the managed DuckDB connection if open."""
        with self._lock:
            if self._connection is not None:
                try:
                    self._connection.close()
                finally:
                    self._connection = None

    @contextmanager
    def cursor(self) -> Generator[duckdb.DuckDBPyConnection, None, None]:
        """Yield an isolated DuckDB cursor and close it on exit."""
        conn = self.open()
        cur = conn.cursor()
        try:
            yield cur
        finally:
            cur.close()

    @contextmanager
    def transaction(self) -> Generator[duckdb.DuckDBPyConnection, None, None]:
        """Yield a DuckDB cursor wrapped in an explicit transaction."""
        with self.cursor() as cur:
            cur.execute("BEGIN TRANSACTION")
            try:
                yield cur
            except Exception:
                try:
                    cur.execute("ROLLBACK")
                except duckdb.Error:
                    pass
                raise
            else:
                cur.execute("COMMIT")

    def __enter__(self) -> "DuckDBManager":
        self.open()
        return self

    def __exit__(self, exc_type: Any, exc_val: Any, exc_tb: Any) -> None:
        self.close()


_manager_lock = threading.RLock()
_default_manager: DuckDBManager | None = None


def get_db_manager(settings: Settings | None = None) -> DuckDBManager:
    """Return a shared DuckDBManager matching the configured database file."""
    global _default_manager
    cfg = settings or get_settings()
    target_path = cfg.resolved_duckdb_path
    with _manager_lock:
        if (
            _default_manager is None
            or _default_manager.db_path != target_path
            or _default_manager.read_only != cfg.duckdb_read_only
        ):
            if _default_manager is not None:
                _default_manager.close()
            _default_manager = DuckDBManager(target_path, read_only=cfg.duckdb_read_only)
        return _default_manager


def reset_db_manager() -> None:
    """Close and clear the cached default DuckDBManager."""
    global _default_manager
    with _manager_lock:
        if _default_manager is not None:
            _default_manager.close()
            _default_manager = None


def get_db_cursor() -> Generator[duckdb.DuckDBPyConnection, None, None]:
    """Dependency helper that yields a managed DuckDB cursor."""
    manager = get_db_manager()
    with manager.cursor() as cur:
        yield cur


class BaseDuckDBRepository:
    """Shared DuckDB execution, transaction, and error-mapping helpers for repositories."""

    def __init__(self, db: DuckDBManager | None = None) -> None:
        self._db = db if db is not None else get_db_manager()

    @contextmanager
    def _read_cursor(
        self, conn: duckdb.DuckDBPyConnection | None = None
    ) -> Generator[duckdb.DuckDBPyConnection, None, None]:
        if conn is not None:
            yield conn
            return
        with self._db.cursor() as cur:
            yield cur

    @contextmanager
    def _write_transaction(
        self, conn: duckdb.DuckDBPyConnection | None = None
    ) -> Generator[duckdb.DuckDBPyConnection, None, None]:
        if conn is not None:
            yield conn
            return
        with self._db.transaction() as cur:
            yield cur

    @staticmethod
    def _row_to_dict(
        cur: duckdb.DuckDBPyConnection, row: tuple[Any, ...] | None
    ) -> dict[str, Any] | None:
        if row is None or not cur.description:
            return None
        columns = [col[0] for col in cur.description]
        return dict(zip(columns, row))

    @staticmethod
    def _rows_to_dicts(
        cur: duckdb.DuckDBPyConnection, rows: list[tuple[Any, ...]]
    ) -> list[dict[str, Any]]:
        if not rows or not cur.description:
            return []
        columns = [col[0] for col in cur.description]
        return [dict(zip(columns, row)) for row in rows]

    def _fetch_one(
        self,
        sql: str,
        params: Sequence[Any] = (),
        *,
        conn: duckdb.DuckDBPyConnection | None = None,
    ) -> dict[str, Any] | None:
        try:
            with self._read_cursor(conn) as cur:
                cur.execute(sql, list(params))
                return self._row_to_dict(cur, cur.fetchone())
        except duckdb.Error as exc:
            raise _map_duckdb_error(exc) from exc

    def _fetch_all(
        self,
        sql: str,
        params: Sequence[Any] = (),
        *,
        conn: duckdb.DuckDBPyConnection | None = None,
    ) -> list[dict[str, Any]]:
        try:
            with self._read_cursor(conn) as cur:
                cur.execute(sql, list(params))
                return self._rows_to_dicts(cur, cur.fetchall())
        except duckdb.Error as exc:
            raise _map_duckdb_error(exc) from exc

    def _execute_returning_one(
        self,
        sql: str,
        params: Sequence[Any] = (),
        *,
        conn: duckdb.DuckDBPyConnection | None = None,
    ) -> dict[str, Any] | None:
        try:
            with self._write_transaction(conn) as cur:
                cur.execute(sql, list(params))
                return self._row_to_dict(cur, cur.fetchone())
        except duckdb.Error as exc:
            raise _map_duckdb_error(exc) from exc

    def _execute_update_and_fetch(
        self,
        update_sql: str,
        update_params: Sequence[Any],
        select_sql: str,
        select_params: Sequence[Any],
        *,
        conn: duckdb.DuckDBPyConnection | None = None,
    ) -> dict[str, Any] | None:
        """Execute an UPDATE without RETURNING and fetch the resulting row.

        DuckDB's UPDATE ... RETURNING raises a foreign-key violation when a parent
        row is referenced by child tables; separating UPDATE and SELECT inside the
        same transaction avoids that limitation while staying atomic.
        """
        try:
            with self._write_transaction(conn) as cur:
                cur.execute(update_sql, list(update_params))
                cur.execute(select_sql, list(select_params))
                return self._row_to_dict(cur, cur.fetchone())
        except duckdb.Error as exc:
            raise _map_duckdb_error(exc) from exc

    def _execute_delete(
        self,
        sql: str,
        params: Sequence[Any] = (),
        *,
        conn: duckdb.DuckDBPyConnection | None = None,
    ) -> bool:
        try:
            with self._write_transaction(conn) as cur:
                cur.execute(sql, list(params))
                return cur.fetchone() is not None
        except duckdb.Error as exc:
            raise _map_duckdb_error(exc) from exc


def _map_duckdb_error(exc: duckdb.Error) -> DatabaseError:
    """Translate native DuckDB errors into repository-consumable exceptions."""
    if isinstance(exc, duckdb.ConstraintException):
        return DatabaseConstraintError(str(exc))
    return DatabaseExecutionError(str(exc))
