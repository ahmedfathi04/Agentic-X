"""DuckDB repository for AnalysisRun and AnalysisRunInput entities."""

from collections.abc import Sequence
from datetime import datetime
from typing import Any

import duckdb

from app.database.connection import BaseDuckDBRepository, _map_duckdb_error

_UNSET: Any = object()


class AnalysisRunRepository(BaseDuckDBRepository):
    """Data-access operations for AnalysisRun and AnalysisRunInput."""

    # ------------------------------------------------------------------
    # AnalysisRun
    # ------------------------------------------------------------------

    def create_run(
        self,
        run_id: str,
        plan_id: str,
        status: str,
        *,
        error_summary: str | None = None,
        started_at: datetime | None = None,
        completed_at: datetime | None = None,
        conn: duckdb.DuckDBPyConnection | None = None,
    ) -> dict[str, Any]:
        """Insert a new AnalysisRun linked to an AnalysisPlan."""
        row = self._execute_returning_one(
            """
            INSERT INTO AnalysisRun (RunID, PlanID, Status, ErrorSummary, StartedAt, CompletedAt)
            VALUES (?, ?, ?, ?, ?, ?)
            RETURNING *
            """,
            [run_id, plan_id, status, error_summary, started_at, completed_at],
            conn=conn,
        )
        assert row is not None
        return row

    def create_run_with_inputs(
        self,
        run_id: str,
        plan_id: str,
        status: str,
        inputs: Sequence[tuple[str, str]],
        *,
        error_summary: str | None = None,
        started_at: datetime | None = None,
        completed_at: datetime | None = None,
        conn: duckdb.DuckDBPyConnection | None = None,
    ) -> dict[str, Any]:
        """Atomically persist an AnalysisRun and its (DatasetID, Role) input bindings."""
        try:
            with self._write_transaction(conn) as tx:
                run = self.create_run(
                    run_id=run_id,
                    plan_id=plan_id,
                    status=status,
                    error_summary=error_summary,
                    started_at=started_at,
                    completed_at=completed_at,
                    conn=tx,
                )
                created_inputs: list[dict[str, Any]] = [
                    self.add_run_input(run_id, dataset_id, role, conn=tx)
                    for dataset_id, role in inputs
                ]
        except duckdb.Error as exc:
            raise _map_duckdb_error(exc) from exc

        return {
            "run": run,
            "inputs": created_inputs,
        }

    def get_run_by_id(
        self,
        run_id: str,
        *,
        conn: duckdb.DuckDBPyConnection | None = None,
    ) -> dict[str, Any] | None:
        """Fetch an AnalysisRun by RunID, or return None if not found."""
        return self._fetch_one(
            "SELECT * FROM AnalysisRun WHERE RunID = ?",
            [run_id],
            conn=conn,
        )

    def list_runs_by_plan(
        self,
        plan_id: str,
        *,
        conn: duckdb.DuckDBPyConnection | None = None,
    ) -> list[dict[str, Any]]:
        """List all historical AnalysisRuns belonging to a PlanID."""
        return self._fetch_all(
            "SELECT * FROM AnalysisRun WHERE PlanID = ? ORDER BY StartedAt DESC NULLS LAST, RunID ASC",
            [plan_id],
            conn=conn,
        )

    def list_runs(
        self,
        *,
        status: str | None = None,
        limit: int | None = None,
        offset: int = 0,
        conn: duckdb.DuckDBPyConnection | None = None,
    ) -> list[dict[str, Any]]:
        """List AnalysisRuns, optionally filtered by Status."""
        sql = "SELECT * FROM AnalysisRun"
        params: list[Any] = []
        if status is not None:
            sql += " WHERE Status = ?"
            params.append(status)
        sql += " ORDER BY StartedAt DESC NULLS LAST, RunID ASC"
        if limit is not None:
            sql += " LIMIT ? OFFSET ?"
            params.extend([limit, offset])
        elif offset > 0:
            sql += " OFFSET ?"
            params.append(offset)
        return self._fetch_all(sql, params, conn=conn)

    def update_run(
        self,
        run_id: str,
        *,
        status: str | None = None,
        error_summary: Any = _UNSET,
        started_at: Any = _UNSET,
        completed_at: Any = _UNSET,
        conn: duckdb.DuckDBPyConnection | None = None,
    ) -> dict[str, Any] | None:
        """Update persisted execution status and timestamps for an AnalysisRun."""
        assignments: list[str] = []
        params: list[Any] = []
        if status is not None:
            assignments.append("Status = ?")
            params.append(status)
        if error_summary is not _UNSET:
            assignments.append("ErrorSummary = ?")
            params.append(error_summary)
        if started_at is not _UNSET:
            assignments.append("StartedAt = ?")
            params.append(started_at)
        if completed_at is not _UNSET:
            assignments.append("CompletedAt = ?")
            params.append(completed_at)

        if not assignments:
            return self.get_run_by_id(run_id, conn=conn)

        params.append(run_id)
        sql = f"UPDATE AnalysisRun SET {', '.join(assignments)} WHERE RunID = ?"
        return self._execute_update_and_fetch(
            sql,
            params,
            "SELECT * FROM AnalysisRun WHERE RunID = ?",
            [run_id],
            conn=conn,
        )

    # ------------------------------------------------------------------
    # AnalysisRunInput
    # ------------------------------------------------------------------

    def add_run_input(
        self,
        run_id: str,
        dataset_id: str,
        role: str,
        *,
        conn: duckdb.DuckDBPyConnection | None = None,
    ) -> dict[str, Any]:
        """Associate a Dataset with an AnalysisRun under a required Role."""
        row = self._execute_returning_one(
            """
            INSERT INTO AnalysisRunInput (RunID, DatasetID, Role)
            VALUES (?, ?, ?)
            RETURNING *
            """,
            [run_id, dataset_id, role],
            conn=conn,
        )
        assert row is not None
        return row

    def get_run_input(
        self,
        run_id: str,
        dataset_id: str,
        *,
        conn: duckdb.DuckDBPyConnection | None = None,
    ) -> dict[str, Any] | None:
        """Fetch a single AnalysisRunInput record by composite key (RunID, DatasetID)."""
        return self._fetch_one(
            "SELECT * FROM AnalysisRunInput WHERE RunID = ? AND DatasetID = ?",
            [run_id, dataset_id],
            conn=conn,
        )

    def list_inputs_by_run(
        self,
        run_id: str,
        *,
        conn: duckdb.DuckDBPyConnection | None = None,
    ) -> list[dict[str, Any]]:
        """List all Dataset inputs associated with a given RunID."""
        return self._fetch_all(
            "SELECT * FROM AnalysisRunInput WHERE RunID = ? ORDER BY DatasetID ASC",
            [run_id],
            conn=conn,
        )

    def list_runs_by_dataset(
        self,
        dataset_id: str,
        *,
        conn: duckdb.DuckDBPyConnection | None = None,
    ) -> list[dict[str, Any]]:
        """List all AnalysisRunInput associations referencing a given DatasetID."""
        return self._fetch_all(
            "SELECT * FROM AnalysisRunInput WHERE DatasetID = ? ORDER BY RunID ASC",
            [dataset_id],
            conn=conn,
        )

    def remove_run_input(
        self,
        run_id: str,
        dataset_id: str,
        *,
        conn: duckdb.DuckDBPyConnection | None = None,
    ) -> bool:
        """Remove a Dataset input association from an AnalysisRun."""
        return self._execute_delete(
            """
            DELETE FROM AnalysisRunInput
            WHERE RunID = ? AND DatasetID = ?
            RETURNING RunID
            """,
            [run_id, dataset_id],
            conn=conn,
        )
