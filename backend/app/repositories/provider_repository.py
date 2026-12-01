"""DuckDB repository for the ProviderConfiguration entity."""

from typing import Any

import duckdb

from app.database.connection import BaseDuckDBRepository


class ProviderRepository(BaseDuckDBRepository):
    """Data-access operations for the independent ProviderConfiguration entity."""

    def create_provider(
        self,
        provider_config_id: str,
        display_name: str,
        provider_type: str,
        *,
        is_enabled: bool = True,
        conn: duckdb.DuckDBPyConnection | None = None,
    ) -> dict[str, Any]:
        """Insert a new ProviderConfiguration record and return the persisted row."""
        row = self._execute_returning_one(
            """
            INSERT INTO ProviderConfiguration (ProviderConfigID, DisplayName, ProviderType, IsEnabled)
            VALUES (?, ?, ?, ?)
            RETURNING *
            """,
            [provider_config_id, display_name, provider_type, is_enabled],
            conn=conn,
        )
        assert row is not None
        return row

    def get_provider_by_id(
        self,
        provider_config_id: str,
        *,
        conn: duckdb.DuckDBPyConnection | None = None,
    ) -> dict[str, Any] | None:
        """Fetch a ProviderConfiguration by ProviderConfigID, or return None."""
        return self._fetch_one(
            "SELECT * FROM ProviderConfiguration WHERE ProviderConfigID = ?",
            [provider_config_id],
            conn=conn,
        )

    def list_providers(
        self,
        *,
        provider_type: str | None = None,
        is_enabled: bool | None = None,
        conn: duckdb.DuckDBPyConnection | None = None,
    ) -> list[dict[str, Any]]:
        """List ProviderConfigurations with optional ProviderType and IsEnabled filters."""
        clauses: list[str] = []
        params: list[Any] = []
        if provider_type is not None:
            clauses.append("ProviderType = ?")
            params.append(provider_type)
        if is_enabled is not None:
            clauses.append("IsEnabled = ?")
            params.append(is_enabled)

        sql = "SELECT * FROM ProviderConfiguration"
        if clauses:
            sql += " WHERE " + " AND ".join(clauses)
        sql += " ORDER BY CreatedAt ASC, ProviderConfigID ASC"
        return self._fetch_all(sql, params, conn=conn)

    def update_provider(
        self,
        provider_config_id: str,
        *,
        display_name: str | None = None,
        provider_type: str | None = None,
        is_enabled: bool | None = None,
        conn: duckdb.DuckDBPyConnection | None = None,
    ) -> dict[str, Any] | None:
        """Update mutable ProviderConfiguration attributes and refresh UpdatedAt."""
        assignments: list[str] = []
        params: list[Any] = []
        if display_name is not None:
            assignments.append("DisplayName = ?")
            params.append(display_name)
        if provider_type is not None:
            assignments.append("ProviderType = ?")
            params.append(provider_type)
        if is_enabled is not None:
            assignments.append("IsEnabled = ?")
            params.append(is_enabled)

        assignments.append("UpdatedAt = CURRENT_TIMESTAMP")
        params.append(provider_config_id)

        sql = f"UPDATE ProviderConfiguration SET {', '.join(assignments)} WHERE ProviderConfigID = ?"
        return self._execute_update_and_fetch(
            sql,
            params,
            "SELECT * FROM ProviderConfiguration WHERE ProviderConfigID = ?",
            [provider_config_id],
            conn=conn,
        )

    def delete_provider(
        self,
        provider_config_id: str,
        *,
        conn: duckdb.DuckDBPyConnection | None = None,
    ) -> bool:
        """Delete a ProviderConfiguration by ProviderConfigID."""
        return self._execute_delete(
            "DELETE FROM ProviderConfiguration WHERE ProviderConfigID = ? RETURNING ProviderConfigID",
            [provider_config_id],
            conn=conn,
        )
