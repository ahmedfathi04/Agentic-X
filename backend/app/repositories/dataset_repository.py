"""DuckDB repository for Dataset, DatasetFile, and DatasetProfile entities."""

from datetime import datetime
from typing import Any

import duckdb

from app.database.connection import BaseDuckDBRepository

_UNSET: Any = object()


class DatasetRepository(BaseDuckDBRepository):
    """Data-access operations for Dataset, DatasetFile, and DatasetProfile."""

    # ------------------------------------------------------------------
    # Dataset
    # ------------------------------------------------------------------

    def create_dataset(
        self,
        dataset_id: str,
        name: str,
        description: str | None = None,
        *,
        conn: duckdb.DuckDBPyConnection | None = None,
    ) -> dict[str, Any]:
        """Insert a new Dataset record and return the persisted row."""
        row = self._execute_returning_one(
            """
            INSERT INTO Dataset (DatasetID, Name, Description)
            VALUES (?, ?, ?)
            RETURNING *
            """,
            [dataset_id, name, description],
            conn=conn,
        )
        assert row is not None
        return row

    def get_dataset_by_id(
        self,
        dataset_id: str,
        *,
        conn: duckdb.DuckDBPyConnection | None = None,
    ) -> dict[str, Any] | None:
        """Fetch a Dataset by DatasetID, or return None if not found."""
        return self._fetch_one(
            "SELECT * FROM Dataset WHERE DatasetID = ?",
            [dataset_id],
            conn=conn,
        )

    def list_datasets(
        self,
        *,
        limit: int | None = None,
        offset: int = 0,
        conn: duckdb.DuckDBPyConnection | None = None,
    ) -> list[dict[str, Any]]:
        """Return Datasets ordered by creation time descending."""
        sql = "SELECT * FROM Dataset ORDER BY CreatedAt DESC, DatasetID ASC"
        params: list[Any] = []
        if limit is not None:
            sql += " LIMIT ? OFFSET ?"
            params.extend([limit, offset])
        elif offset > 0:
            sql += " OFFSET ?"
            params.append(offset)
        return self._fetch_all(sql, params, conn=conn)

    def update_dataset(
        self,
        dataset_id: str,
        *,
        name: str | None = None,
        description: Any = _UNSET,
        conn: duckdb.DuckDBPyConnection | None = None,
    ) -> dict[str, Any] | None:
        """Update mutable Dataset fields and refresh UpdatedAt."""
        assignments: list[str] = []
        params: list[Any] = []
        if name is not None:
            assignments.append("Name = ?")
            params.append(name)
        if description is not _UNSET:
            assignments.append("Description = ?")
            params.append(description)

        assignments.append("UpdatedAt = CURRENT_TIMESTAMP")
        params.append(dataset_id)

        sql = f"UPDATE Dataset SET {', '.join(assignments)} WHERE DatasetID = ?"
        return self._execute_update_and_fetch(
            sql,
            params,
            "SELECT * FROM Dataset WHERE DatasetID = ?",
            [dataset_id],
            conn=conn,
        )

    def delete_dataset(
        self,
        dataset_id: str,
        *,
        conn: duckdb.DuckDBPyConnection | None = None,
    ) -> bool:
        """Delete a Dataset by DatasetID. Returns False if not found."""
        return self._execute_delete(
            "DELETE FROM Dataset WHERE DatasetID = ? RETURNING DatasetID",
            [dataset_id],
            conn=conn,
        )

    # ------------------------------------------------------------------
    # DatasetFile
    # ------------------------------------------------------------------

    def create_dataset_file(
        self,
        dataset_file_id: str,
        dataset_id: str,
        file_name: str,
        file_format: str,
        storage_ref: str,
        *,
        conn: duckdb.DuckDBPyConnection | None = None,
    ) -> dict[str, Any]:
        """Insert a DatasetFile metadata record linked to an existing Dataset."""
        row = self._execute_returning_one(
            """
            INSERT INTO DatasetFile (DatasetFileID, DatasetID, FileName, FileFormat, StorageRef)
            VALUES (?, ?, ?, ?, ?)
            RETURNING *
            """,
            [dataset_file_id, dataset_id, file_name, file_format, storage_ref],
            conn=conn,
        )
        assert row is not None
        return row

    def get_dataset_file_by_id(
        self,
        dataset_file_id: str,
        *,
        conn: duckdb.DuckDBPyConnection | None = None,
    ) -> dict[str, Any] | None:
        """Fetch a DatasetFile by DatasetFileID, or return None if not found."""
        return self._fetch_one(
            "SELECT * FROM DatasetFile WHERE DatasetFileID = ?",
            [dataset_file_id],
            conn=conn,
        )

    def list_dataset_files_by_dataset(
        self,
        dataset_id: str,
        *,
        conn: duckdb.DuckDBPyConnection | None = None,
    ) -> list[dict[str, Any]]:
        """List all DatasetFile records belonging to a Dataset."""
        return self._fetch_all(
            "SELECT * FROM DatasetFile WHERE DatasetID = ? ORDER BY UploadedAt ASC, DatasetFileID ASC",
            [dataset_id],
            conn=conn,
        )

    def delete_dataset_file(
        self,
        dataset_file_id: str,
        *,
        conn: duckdb.DuckDBPyConnection | None = None,
    ) -> bool:
        """Delete a DatasetFile metadata record by DatasetFileID."""
        return self._execute_delete(
            "DELETE FROM DatasetFile WHERE DatasetFileID = ? RETURNING DatasetFileID",
            [dataset_file_id],
            conn=conn,
        )

    # ------------------------------------------------------------------
    # DatasetProfile (historical retention: append-only, no overwrite)
    # ------------------------------------------------------------------

    def create_dataset_profile(
        self,
        profile_id: str,
        dataset_id: str,
        schema_summary: str,
        row_count: int,
        column_count: int,
        *,
        profiled_at: datetime | None = None,
        conn: duckdb.DuckDBPyConnection | None = None,
    ) -> dict[str, Any]:
        """Append a new historical DatasetProfile record for a Dataset."""
        if profiled_at is None:
            row = self._execute_returning_one(
                """
                INSERT INTO DatasetProfile (ProfileID, DatasetID, SchemaSummary, RowCount, ColumnCount)
                VALUES (?, ?, ?, ?, ?)
                RETURNING *
                """,
                [profile_id, dataset_id, schema_summary, row_count, column_count],
                conn=conn,
            )
        else:
            row = self._execute_returning_one(
                """
                INSERT INTO DatasetProfile (ProfileID, DatasetID, SchemaSummary, RowCount, ColumnCount, ProfiledAt)
                VALUES (?, ?, ?, ?, ?, ?)
                RETURNING *
                """,
                [profile_id, dataset_id, schema_summary, row_count, column_count, profiled_at],
                conn=conn,
            )
        assert row is not None
        return row

    def get_dataset_profile_by_id(
        self,
        profile_id: str,
        *,
        conn: duckdb.DuckDBPyConnection | None = None,
    ) -> dict[str, Any] | None:
        """Fetch a specific historical DatasetProfile by ProfileID."""
        return self._fetch_one(
            "SELECT * FROM DatasetProfile WHERE ProfileID = ?",
            [profile_id],
            conn=conn,
        )

    def list_dataset_profiles_by_dataset(
        self,
        dataset_id: str,
        *,
        conn: duckdb.DuckDBPyConnection | None = None,
    ) -> list[dict[str, Any]]:
        """List all historical DatasetProfile records for a Dataset (newest first)."""
        return self._fetch_all(
            "SELECT * FROM DatasetProfile WHERE DatasetID = ? ORDER BY ProfiledAt DESC, ProfileID DESC",
            [dataset_id],
            conn=conn,
        )

    def get_latest_dataset_profile(
        self,
        dataset_id: str,
        *,
        conn: duckdb.DuckDBPyConnection | None = None,
    ) -> dict[str, Any] | None:
        """Return the most recent DatasetProfile for a Dataset, or None if never profiled."""
        return self._fetch_one(
            "SELECT * FROM DatasetProfile WHERE DatasetID = ? ORDER BY ProfiledAt DESC, ProfileID DESC LIMIT 1",
            [dataset_id],
            conn=conn,
        )
