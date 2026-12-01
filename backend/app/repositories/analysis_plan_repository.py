"""DuckDB repository for AnalysisPlan, PlanStep, and PlanStepDependency entities."""

from collections.abc import Mapping, Sequence
from datetime import datetime
from typing import Any

import duckdb

from app.database.connection import BaseDuckDBRepository, _map_duckdb_error

_UNSET: Any = object()


class AnalysisPlanRepository(BaseDuckDBRepository):
    """Data-access operations for AnalysisPlan, PlanStep, and PlanStepDependency."""

    # ------------------------------------------------------------------
    # AnalysisPlan
    # ------------------------------------------------------------------

    def create_plan(
        self,
        plan_id: str,
        status: str,
        *,
        approved_at: datetime | None = None,
        conn: duckdb.DuckDBPyConnection | None = None,
    ) -> dict[str, Any]:
        """Insert a new AnalysisPlan record and return the persisted row."""
        row = self._execute_returning_one(
            """
            INSERT INTO AnalysisPlan (PlanID, Status, ApprovedAt)
            VALUES (?, ?, ?)
            RETURNING *
            """,
            [plan_id, status, approved_at],
            conn=conn,
        )
        assert row is not None
        return row

    def create_plan_with_steps(
        self,
        plan_id: str,
        status: str,
        steps: Sequence[Mapping[str, Any]],
        dependencies: Sequence[tuple[str, str]] = (),
        *,
        approved_at: datetime | None = None,
        conn: duckdb.DuckDBPyConnection | None = None,
    ) -> dict[str, Any]:
        """Atomically persist an AnalysisPlan along with its PlanSteps and dependencies."""
        try:
            with self._write_transaction(conn) as tx:
                plan = self.create_plan(plan_id, status, approved_at=approved_at, conn=tx)
                created_steps: list[dict[str, Any]] = []
                for step in steps:
                    created_steps.append(
                        self.create_step(
                            step_id=step["step_id"],
                            plan_id=plan_id,
                            execution_order=step["execution_order"],
                            status=step["status"],
                            step_type=step["step_type"],
                            description=step.get("description"),
                            conn=tx,
                        )
                    )
                created_deps: list[dict[str, Any]] = []
                for step_id, depends_on_step_id in dependencies:
                    created_deps.append(
                        self.add_step_dependency(step_id, depends_on_step_id, conn=tx)
                    )
        except duckdb.Error as exc:
            raise _map_duckdb_error(exc) from exc

        return {
            "plan": plan,
            "steps": created_steps,
            "dependencies": created_deps,
        }

    def get_plan_by_id(
        self,
        plan_id: str,
        *,
        conn: duckdb.DuckDBPyConnection | None = None,
    ) -> dict[str, Any] | None:
        """Fetch an AnalysisPlan by PlanID, or return None if not found."""
        return self._fetch_one(
            "SELECT * FROM AnalysisPlan WHERE PlanID = ?",
            [plan_id],
            conn=conn,
        )

    def list_plans(
        self,
        *,
        status: str | None = None,
        limit: int | None = None,
        offset: int = 0,
        conn: duckdb.DuckDBPyConnection | None = None,
    ) -> list[dict[str, Any]]:
        """List AnalysisPlans, optionally filtered by Status."""
        sql = "SELECT * FROM AnalysisPlan"
        params: list[Any] = []
        if status is not None:
            sql += " WHERE Status = ?"
            params.append(status)
        sql += " ORDER BY CreatedAt DESC, PlanID ASC"
        if limit is not None:
            sql += " LIMIT ? OFFSET ?"
            params.extend([limit, offset])
        elif offset > 0:
            sql += " OFFSET ?"
            params.append(offset)
        return self._fetch_all(sql, params, conn=conn)

    def update_plan(
        self,
        plan_id: str,
        *,
        status: str | None = None,
        approved_at: Any = _UNSET,
        conn: duckdb.DuckDBPyConnection | None = None,
    ) -> dict[str, Any] | None:
        """Update persisted AnalysisPlan fields and return the updated row."""
        assignments: list[str] = []
        params: list[Any] = []
        if status is not None:
            assignments.append("Status = ?")
            params.append(status)
        if approved_at is not _UNSET:
            assignments.append("ApprovedAt = ?")
            params.append(approved_at)

        if not assignments:
            return self.get_plan_by_id(plan_id, conn=conn)

        params.append(plan_id)
        sql = f"UPDATE AnalysisPlan SET {', '.join(assignments)} WHERE PlanID = ?"
        return self._execute_update_and_fetch(
            sql,
            params,
            "SELECT * FROM AnalysisPlan WHERE PlanID = ?",
            [plan_id],
            conn=conn,
        )

    def delete_plan(
        self,
        plan_id: str,
        *,
        conn: duckdb.DuckDBPyConnection | None = None,
    ) -> bool:
        """Delete an AnalysisPlan by PlanID. Respects FK constraints."""
        return self._execute_delete(
            "DELETE FROM AnalysisPlan WHERE PlanID = ? RETURNING PlanID",
            [plan_id],
            conn=conn,
        )

    # ------------------------------------------------------------------
    # PlanStep
    # ------------------------------------------------------------------

    def create_step(
        self,
        step_id: str,
        plan_id: str,
        execution_order: int,
        status: str,
        step_type: str,
        description: str | None = None,
        *,
        conn: duckdb.DuckDBPyConnection | None = None,
    ) -> dict[str, Any]:
        """Insert a PlanStep belonging to an AnalysisPlan."""
        row = self._execute_returning_one(
            """
            INSERT INTO PlanStep (StepID, PlanID, ExecutionOrder, Status, Description, StepType)
            VALUES (?, ?, ?, ?, ?, ?)
            RETURNING *
            """,
            [step_id, plan_id, execution_order, status, description, step_type],
            conn=conn,
        )
        assert row is not None
        return row

    def get_step_by_id(
        self,
        step_id: str,
        *,
        conn: duckdb.DuckDBPyConnection | None = None,
    ) -> dict[str, Any] | None:
        """Fetch a PlanStep by StepID, or return None if not found."""
        return self._fetch_one(
            "SELECT * FROM PlanStep WHERE StepID = ?",
            [step_id],
            conn=conn,
        )

    def list_steps_by_plan(
        self,
        plan_id: str,
        *,
        conn: duckdb.DuckDBPyConnection | None = None,
    ) -> list[dict[str, Any]]:
        """List PlanSteps for a given PlanID ordered by ExecutionOrder."""
        return self._fetch_all(
            "SELECT * FROM PlanStep WHERE PlanID = ? ORDER BY ExecutionOrder ASC, StepID ASC",
            [plan_id],
            conn=conn,
        )

    def update_step(
        self,
        step_id: str,
        *,
        execution_order: int | None = None,
        status: str | None = None,
        description: Any = _UNSET,
        step_type: str | None = None,
        conn: duckdb.DuckDBPyConnection | None = None,
    ) -> dict[str, Any] | None:
        """Update mutable PlanStep attributes and return the updated row."""
        assignments: list[str] = []
        params: list[Any] = []
        if execution_order is not None:
            assignments.append("ExecutionOrder = ?")
            params.append(execution_order)
        if status is not None:
            assignments.append("Status = ?")
            params.append(status)
        if description is not _UNSET:
            assignments.append("Description = ?")
            params.append(description)
        if step_type is not None:
            assignments.append("StepType = ?")
            params.append(step_type)

        if not assignments:
            return self.get_step_by_id(step_id, conn=conn)

        params.append(step_id)
        sql = f"UPDATE PlanStep SET {', '.join(assignments)} WHERE StepID = ?"
        return self._execute_update_and_fetch(
            sql,
            params,
            "SELECT * FROM PlanStep WHERE StepID = ?",
            [step_id],
            conn=conn,
        )

    def delete_step(
        self,
        step_id: str,
        *,
        conn: duckdb.DuckDBPyConnection | None = None,
    ) -> bool:
        """Delete a PlanStep by StepID. Respects PlanStepDependency FK constraints."""
        return self._execute_delete(
            "DELETE FROM PlanStep WHERE StepID = ? RETURNING StepID",
            [step_id],
            conn=conn,
        )

    # ------------------------------------------------------------------
    # PlanStepDependency
    # ------------------------------------------------------------------

    def add_step_dependency(
        self,
        step_id: str,
        depends_on_step_id: str,
        *,
        conn: duckdb.DuckDBPyConnection | None = None,
    ) -> dict[str, Any]:
        """Record a dependency edge (StepID depends on DependsOnStepID)."""
        row = self._execute_returning_one(
            """
            INSERT INTO PlanStepDependency (StepID, DependsOnStepID)
            VALUES (?, ?)
            RETURNING *
            """,
            [step_id, depends_on_step_id],
            conn=conn,
        )
        assert row is not None
        return row

    def get_step_dependency(
        self,
        step_id: str,
        depends_on_step_id: str,
        *,
        conn: duckdb.DuckDBPyConnection | None = None,
    ) -> dict[str, Any] | None:
        """Fetch a specific PlanStepDependency pair, or None if not present."""
        return self._fetch_one(
            "SELECT * FROM PlanStepDependency WHERE StepID = ? AND DependsOnStepID = ?",
            [step_id, depends_on_step_id],
            conn=conn,
        )

    def list_dependencies_for_step(
        self,
        step_id: str,
        *,
        conn: duckdb.DuckDBPyConnection | None = None,
    ) -> list[dict[str, Any]]:
        """List all prerequisite dependency edges for a given StepID."""
        return self._fetch_all(
            "SELECT * FROM PlanStepDependency WHERE StepID = ? ORDER BY DependsOnStepID ASC",
            [step_id],
            conn=conn,
        )

    def list_dependents_of_step(
        self,
        depends_on_step_id: str,
        *,
        conn: duckdb.DuckDBPyConnection | None = None,
    ) -> list[dict[str, Any]]:
        """List all dependency edges where DependsOnStepID is a prerequisite."""
        return self._fetch_all(
            "SELECT * FROM PlanStepDependency WHERE DependsOnStepID = ? ORDER BY StepID ASC",
            [depends_on_step_id],
            conn=conn,
        )

    def list_dependencies_by_plan(
        self,
        plan_id: str,
        *,
        conn: duckdb.DuckDBPyConnection | None = None,
    ) -> list[dict[str, Any]]:
        """List all dependency edges associated with steps of a given PlanID."""
        return self._fetch_all(
            """
            SELECT d.StepID, d.DependsOnStepID
            FROM PlanStepDependency d
            INNER JOIN PlanStep s ON s.StepID = d.StepID
            WHERE s.PlanID = ?
            ORDER BY d.StepID ASC, d.DependsOnStepID ASC
            """,
            [plan_id],
            conn=conn,
        )

    def remove_step_dependency(
        self,
        step_id: str,
        depends_on_step_id: str,
        *,
        conn: duckdb.DuckDBPyConnection | None = None,
    ) -> bool:
        """Delete a specific dependency edge between two PlanSteps."""
        return self._execute_delete(
            """
            DELETE FROM PlanStepDependency
            WHERE StepID = ? AND DependsOnStepID = ?
            RETURNING StepID
            """,
            [step_id, depends_on_step_id],
            conn=conn,
        )
