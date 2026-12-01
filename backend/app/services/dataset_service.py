"""Service Layer for Dataset, DatasetFile, and DatasetProfile workflows."""

from collections.abc import Generator
from contextlib import contextmanager
from datetime import datetime
from typing import Any
import uuid

from app.database.connection import DatabaseConstraintError, DatabaseError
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


@contextmanager
def _shared_transaction(repo: Any) -> Generator[Any, None, None]:
    """Open a shared repository transaction when supported by the injected repo."""
    db = getattr(repo, "_db", None)
    if db is not None and callable(getattr(db, "transaction", None)):
        with db.transaction() as tx:
            yield tx
    else:
        yield None


class DatasetService:
    """Business workflows for Datasets, associated DatasetFiles, and historical DatasetProfiles."""

    def __init__(
        self,
        dataset_repo: DatasetRepository | None = None,
        run_repo: AnalysisRunRepository | None = None,
    ) -> None:
        self._dataset_repo = dataset_repo if dataset_repo is not None else DatasetRepository()
        self._run_repo = run_repo if run_repo is not None else AnalysisRunRepository()

    # ------------------------------------------------------------------
    # Dataset workflows
    # ------------------------------------------------------------------

    def create_dataset(
        self,
        name: str,
        description: str | None = None,
        *,
        dataset_id: str | None = None,
    ) -> dict[str, Any]:
        """Create a new Dataset after validating required metadata."""
        clean_name = _require_non_empty(name, "Dataset name")
        resolved_id = _require_non_empty(dataset_id, "DatasetID") if dataset_id is not None else str(uuid.uuid4())
        try:
            return self._dataset_repo.create_dataset(resolved_id, clean_name, description)
        except DatabaseConstraintError as exc:
            raise ConflictError(f"Dataset '{resolved_id}' already exists.") from exc
        except DatabaseError as exc:
            raise ServiceError("Failed to create dataset.") from exc

    def create_dataset_with_file(
        self,
        name: str,
        file_name: str,
        file_format: str,
        storage_ref: str,
        *,
        description: str | None = None,
        dataset_id: str | None = None,
        dataset_file_id: str | None = None,
    ) -> dict[str, Any]:
        """Atomically create a Dataset and register its initial DatasetFile metadata."""
        clean_name = _require_non_empty(name, "Dataset name")
        clean_file_name = _require_non_empty(file_name, "FileName")
        clean_file_format = _require_non_empty(file_format, "FileFormat")
        clean_storage_ref = _require_non_empty(storage_ref, "StorageRef")
        resolved_dataset_id = (
            _require_non_empty(dataset_id, "DatasetID") if dataset_id is not None else str(uuid.uuid4())
        )
        resolved_file_id = (
            _require_non_empty(dataset_file_id, "DatasetFileID")
            if dataset_file_id is not None
            else str(uuid.uuid4())
        )

        try:
            with _shared_transaction(self._dataset_repo) as tx:
                dataset = self._dataset_repo.create_dataset(
                    resolved_dataset_id,
                    clean_name,
                    description,
                    conn=tx,
                )
                dataset_file = self._dataset_repo.create_dataset_file(
                    resolved_file_id,
                    resolved_dataset_id,
                    clean_file_name,
                    clean_file_format,
                    clean_storage_ref,
                    conn=tx,
                )
        except DatabaseConstraintError as exc:
            raise ConflictError("Dataset or file identifier already exists.") from exc
        except DatabaseError as exc:
            raise ServiceError("Failed to create dataset with file metadata.") from exc

        return {"dataset": dataset, "file": dataset_file}

    def get_dataset(self, dataset_id: str) -> dict[str, Any]:
        """Retrieve a Dataset by ID or raise ResourceNotFoundError."""
        clean_id = _require_non_empty(dataset_id, "DatasetID")
        dataset = self._dataset_repo.get_dataset_by_id(clean_id)
        if dataset is None:
            raise ResourceNotFoundError(f"Dataset '{clean_id}' was not found.")
        return dataset

    def get_dataset_details(self, dataset_id: str) -> dict[str, Any]:
        """Retrieve a Dataset along with its files and latest historical profile."""
        dataset = self.get_dataset(dataset_id)
        clean_id = dataset["DatasetID"]
        files = self._dataset_repo.list_dataset_files_by_dataset(clean_id)
        latest_profile = self._dataset_repo.get_latest_dataset_profile(clean_id)
        return {
            "dataset": dataset,
            "files": files,
            "latest_profile": latest_profile,
        }

    def list_datasets(self, *, limit: int | None = None, offset: int = 0) -> list[dict[str, Any]]:
        """List Datasets with pagination parameter validation."""
        if limit is not None and limit < 1:
            raise ValidationError("limit must be at least 1.")
        if offset < 0:
            raise ValidationError("offset must be non-negative.")
        return self._dataset_repo.list_datasets(limit=limit, offset=offset)

    def update_dataset(
        self,
        dataset_id: str,
        *,
        name: str | None = None,
        description: Any = _UNSET,
    ) -> dict[str, Any]:
        """Update mutable Dataset metadata fields."""
        clean_id = _require_non_empty(dataset_id, "DatasetID")
        clean_name = _require_non_empty(name, "Dataset name") if name is not None else None
        update_kwargs: dict[str, Any] = {"name": clean_name}
        if description is not _UNSET:
            update_kwargs["description"] = description
        updated = self._dataset_repo.update_dataset(clean_id, **update_kwargs)
        if updated is None:
            raise ResourceNotFoundError(f"Dataset '{clean_id}' was not found.")
        return updated

    def delete_dataset(self, dataset_id: str) -> None:
        """Delete a Dataset only if it has no associated files, profiles, or run inputs."""
        clean_id = _require_non_empty(dataset_id, "DatasetID")
        self.get_dataset(clean_id)

        if self._dataset_repo.list_dataset_files_by_dataset(clean_id):
            raise ConflictError(
                f"Dataset '{clean_id}' cannot be deleted while DatasetFile records exist."
            )
        if self._dataset_repo.list_dataset_profiles_by_dataset(clean_id):
            raise ConflictError(
                f"Dataset '{clean_id}' cannot be deleted while historical DatasetProfile records exist."
            )
        if self._run_repo.list_runs_by_dataset(clean_id):
            raise ConflictError(
                f"Dataset '{clean_id}' cannot be deleted while referenced by AnalysisRunInput records."
            )

        try:
            deleted = self._dataset_repo.delete_dataset(clean_id)
        except DatabaseConstraintError as exc:
            raise ConflictError(
                f"Dataset '{clean_id}' cannot be deleted because it is still referenced."
            ) from exc
        if not deleted:
            raise ResourceNotFoundError(f"Dataset '{clean_id}' was not found.")

    # ------------------------------------------------------------------
    # DatasetFile workflows
    # ------------------------------------------------------------------

    def add_dataset_file(
        self,
        dataset_id: str,
        file_name: str,
        file_format: str,
        storage_ref: str,
        *,
        dataset_file_id: str | None = None,
    ) -> dict[str, Any]:
        """Register a new DatasetFile metadata record under an existing Dataset."""
        clean_dataset_id = _require_non_empty(dataset_id, "DatasetID")
        self.get_dataset(clean_dataset_id)

        clean_file_name = _require_non_empty(file_name, "FileName")
        clean_file_format = _require_non_empty(file_format, "FileFormat")
        clean_storage_ref = _require_non_empty(storage_ref, "StorageRef")
        resolved_file_id = (
            _require_non_empty(dataset_file_id, "DatasetFileID")
            if dataset_file_id is not None
            else str(uuid.uuid4())
        )

        try:
            return self._dataset_repo.create_dataset_file(
                resolved_file_id,
                clean_dataset_id,
                clean_file_name,
                clean_file_format,
                clean_storage_ref,
            )
        except DatabaseConstraintError as exc:
            raise ConflictError(f"DatasetFile '{resolved_file_id}' already exists.") from exc
        except DatabaseError as exc:
            raise ServiceError("Failed to register dataset file.") from exc

    def get_dataset_file(self, dataset_file_id: str) -> dict[str, Any]:
        """Retrieve a DatasetFile by ID or raise ResourceNotFoundError."""
        clean_id = _require_non_empty(dataset_file_id, "DatasetFileID")
        record = self._dataset_repo.get_dataset_file_by_id(clean_id)
        if record is None:
            raise ResourceNotFoundError(f"DatasetFile '{clean_id}' was not found.")
        return record

    def list_dataset_files(self, dataset_id: str) -> list[dict[str, Any]]:
        """List all DatasetFile records associated with an existing Dataset."""
        clean_dataset_id = _require_non_empty(dataset_id, "DatasetID")
        self.get_dataset(clean_dataset_id)
        return self._dataset_repo.list_dataset_files_by_dataset(clean_dataset_id)

    def remove_dataset_file(self, dataset_file_id: str) -> None:
        """Delete a DatasetFile metadata record."""
        clean_id = _require_non_empty(dataset_file_id, "DatasetFileID")
        deleted = self._dataset_repo.delete_dataset_file(clean_id)
        if not deleted:
            raise ResourceNotFoundError(f"DatasetFile '{clean_id}' was not found.")

    # ------------------------------------------------------------------
    # DatasetProfile workflows (append-only historical retention)
    # ------------------------------------------------------------------

    def record_dataset_profile(
        self,
        dataset_id: str,
        schema_summary: str,
        row_count: int,
        column_count: int,
        *,
        profile_id: str | None = None,
        profiled_at: datetime | None = None,
    ) -> dict[str, Any]:
        """Append a new historical DatasetProfile record without overwriting prior profiles."""
        clean_dataset_id = _require_non_empty(dataset_id, "DatasetID")
        self.get_dataset(clean_dataset_id)

        if schema_summary is None or not isinstance(schema_summary, str):
            raise ValidationError("SchemaSummary must be a string.")
        if row_count < 0:
            raise ValidationError("RowCount must be non-negative.")
        if column_count < 0:
            raise ValidationError("ColumnCount must be non-negative.")

        resolved_profile_id = (
            _require_non_empty(profile_id, "ProfileID")
            if profile_id is not None
            else str(uuid.uuid4())
        )

        try:
            return self._dataset_repo.create_dataset_profile(
                resolved_profile_id,
                clean_dataset_id,
                schema_summary,
                row_count,
                column_count,
                profiled_at=profiled_at,
            )
        except DatabaseConstraintError as exc:
            raise ConflictError(f"DatasetProfile '{resolved_profile_id}' already exists.") from exc
        except DatabaseError as exc:
            raise ServiceError("Failed to record dataset profile.") from exc

    def get_dataset_profile(self, profile_id: str) -> dict[str, Any]:
        """Retrieve a specific historical DatasetProfile by ProfileID."""
        clean_id = _require_non_empty(profile_id, "ProfileID")
        profile = self._dataset_repo.get_dataset_profile_by_id(clean_id)
        if profile is None:
            raise ResourceNotFoundError(f"DatasetProfile '{clean_id}' was not found.")
        return profile

    def list_dataset_profiles(self, dataset_id: str) -> list[dict[str, Any]]:
        """List all historical DatasetProfile records for an existing Dataset."""
        clean_dataset_id = _require_non_empty(dataset_id, "DatasetID")
        self.get_dataset(clean_dataset_id)
        return self._dataset_repo.list_dataset_profiles_by_dataset(clean_dataset_id)

    def get_latest_dataset_profile(self, dataset_id: str) -> dict[str, Any] | None:
        """Return the newest DatasetProfile for a Dataset, or None if not yet profiled."""
        clean_dataset_id = _require_non_empty(dataset_id, "DatasetID")
        self.get_dataset(clean_dataset_id)
        return self._dataset_repo.get_latest_dataset_profile(clean_dataset_id)
