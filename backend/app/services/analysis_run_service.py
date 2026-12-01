"""Service Layer for AnalysisRun and AnalysisRunInput workflows."""

from collections.abc import Sequence
from datetime import datetime
from typing import Any
import uuid

from app.database.connection import DatabaseConstraintError, DatabaseError
from app.repositories.analysis_plan_repository import AnalysisPlanRepository
from app.repositories.analysis_run_repository import AnalysisRunRepository
from app.repositories.dataset_repository import DatasetRepository
from app.services.exceptions import (
    ConflictError,
    ResourceNotFoundError,
    ServiceError,
    ValidationError,
    require_non_empty,
)

_UNSET: Any = object()
_require_non_empty = require_non_empty


def _validate_timestamps(started_at: datetime | None, completed_at: datetime | None) -> None:
    """Ensure CompletedAt is not earlier than StartedAt when both are present."""
    if started_at is not None and completed_at is not None and completed_at < started_at:
        raise ValidationError("CompletedAt cannot be earlier than StartedAt.")


class AnalysisRunService:
    """Business workflows for AnalysisRuns and AnalysisRunInput associations."""

    def __init__(
        self,
        run_repo: AnalysisRunRepository | None = None,
        plan_repo: AnalysisPlanRepository | None = None,
        dataset_repo: DatasetRepository | None = None,
    ) -> None:
        self._run_repo = run_repo if run_repo is not None else AnalysisRunRepository()
        self._plan_repo = plan_repo if plan_repo is not None else AnalysisPlanRepository()
        self._dataset_repo = dataset_repo if dataset_repo is not None else DatasetRepository()

    # ------------------------------------------------------------------
    # AnalysisRun workflows
    # ------------------------------------------------------------------

    def create_run(
        self,
        plan_id: str,
        status: str = "pending",
        *,
        run_id: str | None = None,
        inputs: Sequence[tuple[str, str]] | None = None,
        error_summary: str | None = None,
        started_at: datetime | None = None,
        completed_at: datetime | None = None,
    ) -> dict[str, Any]:
        """Create a new AnalysisRun for an existing AnalysisPlan, optionally with input datasets."""
        clean_plan_id = _require_non_empty(plan_id, "PlanID")
        if self._plan_repo.get_plan_by_id(clean_plan_id) is None:
            raise ResourceNotFoundError(f"AnalysisPlan '{clean_plan_id}' was not found.")

        clean_status = _require_non_empty(status, "Status")
        _validate_timestamps(started_at, completed_at)
        resolved_run_id = _require_non_empty(run_id, "RunID") if run_id is not None else str(uuid.uuid4())

        if not inputs:
            try:
                run = self._run_repo.create_run(
                    resolved_run_id,
                    clean_plan_id,
                    clean_status,
                    error_summary=error_summary,
                    started_at=started_at,
                    completed_at=completed_at,
                )
            except DatabaseConstraintError as exc:
                raise ConflictError(f"AnalysisRun '{resolved_run_id}' already exists.") from exc
            except DatabaseError as exc:
                raise ServiceError("Failed to create analysis run.") from exc
            return {"run": run, "inputs": []}

        normalized_inputs: list[tuple[str, str]] = []
        seen_datasets: set[str] = set()
        for raw_dataset_id, raw_role in inputs:
            ds_id = _require_non_empty(raw_dataset_id, "DatasetID")
            role = _require_non_empty(raw_role, "Role")
            if ds_id in seen_datasets:
                raise ConflictError(
                    f"Dataset '{ds_id}' can only have one role within AnalysisRun '{resolved_run_id}'."
                )
            if self._dataset_repo.get_dataset_by_id(ds_id) is None:
                raise ResourceNotFoundError(f"Dataset '{ds_id}' was not found.")
            seen_datasets.add(ds_id)
            normalized_inputs.append((ds_id, role))

        try:
            return self._run_repo.create_run_with_inputs(
                resolved_run_id,
                clean_plan_id,
                clean_status,
                normalized_inputs,
                error_summary=error_summary,
                started_at=started_at,
                completed_at=completed_at,
            )
        except DatabaseConstraintError as exc:
            raise ConflictError(f"AnalysisRun '{resolved_run_id}' conflicts with existing records.") from exc
        except DatabaseError as exc:
            raise ServiceError("Failed to create analysis run with inputs.") from exc

    def get_run(self, run_id: str) -> dict[str, Any]:
        """Retrieve an AnalysisRun by RunID or raise ResourceNotFoundError."""
        clean_id = _require_non_empty(run_id, "RunID")
        run = self._run_repo.get_run_by_id(clean_id)
        if run is None:
            raise ResourceNotFoundError(f"AnalysisRun '{clean_id}' was not found.")
        return run

    def get_run_details(self, run_id: str) -> dict[str, Any]:
        """Retrieve an AnalysisRun along with its associated AnalysisRunInput records."""
        run = self.get_run(run_id)
        inputs = self._run_repo.list_inputs_by_run(run["RunID"])
        return {"run": run, "inputs": inputs}

    def list_runs_by_plan(self, plan_id: str) -> list[dict[str, Any]]:
        """List all historical AnalysisRuns belonging to an existing AnalysisPlan."""
        clean_plan_id = _require_non_empty(plan_id, "PlanID")
        if self._plan_repo.get_plan_by_id(clean_plan_id) is None:
            raise ResourceNotFoundError(f"AnalysisPlan '{clean_plan_id}' was not found.")
        return self._run_repo.list_runs_by_plan(clean_plan_id)

    def list_runs(
        self,
        *,
        status: str | None = None,
        limit: int | None = None,
        offset: int = 0,
    ) -> list[dict[str, Any]]:
        """List AnalysisRuns with optional Status filter and pagination."""
        clean_status = _require_non_empty(status, "Status") if status is not None else None
        if limit is not None and limit < 1:
            raise ValidationError("limit must be at least 1.")
        if offset < 0:
            raise ValidationError("offset must be non-negative.")
        return self._run_repo.list_runs(status=clean_status, limit=limit, offset=offset)

    def update_run_status(
        self,
        run_id: str,
        status: str,
        *,
        error_summary: Any = _UNSET,
        started_at: Any = _UNSET,
        completed_at: Any = _UNSET,
    ) -> dict[str, Any]:
        """Update execution status, error summary, and timestamps for an AnalysisRun."""
        existing = self.get_run(run_id)
        clean_status = _require_non_empty(status, "Status")

        effective_started = existing["StartedAt"] if started_at is _UNSET else started_at
        effective_completed = existing["CompletedAt"] if completed_at is _UNSET else completed_at
        _validate_timestamps(effective_started, effective_completed)

        update_kwargs: dict[str, Any] = {"status": clean_status}
        if error_summary is not _UNSET:
            update_kwargs["error_summary"] = error_summary
        if started_at is not _UNSET:
            update_kwargs["started_at"] = started_at
        if completed_at is not _UNSET:
            update_kwargs["completed_at"] = completed_at

        updated = self._run_repo.update_run(existing["RunID"], **update_kwargs)
        if updated is None:
            raise ResourceNotFoundError(f"AnalysisRun '{existing['RunID']}' was not found.")
        return updated

    # ------------------------------------------------------------------
    # AnalysisRunInput workflows
    # ------------------------------------------------------------------

    def add_run_input(self, run_id: str, dataset_id: str, role: str) -> dict[str, Any]:
        """Associate a Dataset with an AnalysisRun under a required Role."""
        clean_run_id = _require_non_empty(run_id, "RunID")
        clean_dataset_id = _require_non_empty(dataset_id, "DatasetID")
        clean_role = _require_non_empty(role, "Role")

        self.get_run(clean_run_id)
        if self._dataset_repo.get_dataset_by_id(clean_dataset_id) is None:
            raise ResourceNotFoundError(f"Dataset '{clean_dataset_id}' was not found.")

        if self._run_repo.get_run_input(clean_run_id, clean_dataset_id) is not None:
            raise ConflictError(
                f"Dataset '{clean_dataset_id}' is already associated with AnalysisRun '{clean_run_id}'."
            )

        try:
            return self._run_repo.add_run_input(clean_run_id, clean_dataset_id, clean_role)
        except DatabaseConstraintError as exc:
            raise ConflictError(
                f"Dataset '{clean_dataset_id}' is already associated with AnalysisRun '{clean_run_id}'."
            ) from exc
        except DatabaseError as exc:
            raise ServiceError("Failed to add analysis run input.") from exc

    def list_run_inputs(self, run_id: str) -> list[dict[str, Any]]:
        """List all Dataset input associations for an existing AnalysisRun."""
        clean_run_id = _require_non_empty(run_id, "RunID")
        self.get_run(clean_run_id)
        return self._run_repo.list_inputs_by_run(clean_run_id)

    def remove_run_input(self, run_id: str, dataset_id: str) -> None:
        """Remove a Dataset input association from an AnalysisRun."""
        clean_run_id = _require_non_empty(run_id, "RunID")
        clean_dataset_id = _require_non_empty(dataset_id, "DatasetID")
        removed = self._run_repo.remove_run_input(clean_run_id, clean_dataset_id)
        if not removed:
            raise ResourceNotFoundError(
                f"Input dataset '{clean_dataset_id}' was not found on AnalysisRun '{clean_run_id}'."
            )
