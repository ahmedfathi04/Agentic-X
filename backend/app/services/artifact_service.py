"""Service Layer for AnalysisArtifact metadata workflows."""

from typing import Any
import uuid

from app.database.connection import DatabaseConstraintError, DatabaseError
from app.repositories.analysis_run_repository import AnalysisRunRepository
from app.repositories.artifact_repository import ArtifactRepository
from app.services.exceptions import (
    ConflictError,
    ResourceNotFoundError,
    ServiceError,
    ValidationError,
    require_non_empty,
)

_require_non_empty = require_non_empty


class ArtifactService:
    """Business workflows for AnalysisArtifact metadata records."""

    def __init__(
        self,
        artifact_repo: ArtifactRepository | None = None,
        run_repo: AnalysisRunRepository | None = None,
    ) -> None:
        self._artifact_repo = artifact_repo if artifact_repo is not None else ArtifactRepository()
        self._run_repo = run_repo if run_repo is not None else AnalysisRunRepository()

    def create_artifact(
        self,
        run_id: str,
        artifact_type: str,
        storage_ref: str,
        *,
        description: str | None = None,
        artifact_id: str | None = None,
    ) -> dict[str, Any]:
        """Store metadata for an AnalysisArtifact produced by an existing AnalysisRun."""
        clean_run_id = _require_non_empty(run_id, "RunID")
        if self._run_repo.get_run_by_id(clean_run_id) is None:
            raise ResourceNotFoundError(f"AnalysisRun '{clean_run_id}' was not found.")

        clean_type = _require_non_empty(artifact_type, "ArtifactType")
        clean_storage_ref = _require_non_empty(storage_ref, "StorageRef")
        resolved_artifact_id = (
            _require_non_empty(artifact_id, "ArtifactID")
            if artifact_id is not None
            else str(uuid.uuid4())
        )

        try:
            return self._artifact_repo.create_artifact(
                resolved_artifact_id,
                clean_run_id,
                clean_type,
                clean_storage_ref,
                description=description,
            )
        except DatabaseConstraintError as exc:
            raise ConflictError(f"AnalysisArtifact '{resolved_artifact_id}' already exists.") from exc
        except DatabaseError as exc:
            raise ServiceError("Failed to create analysis artifact metadata.") from exc

    def get_artifact(self, artifact_id: str) -> dict[str, Any]:
        """Retrieve AnalysisArtifact metadata by ArtifactID or raise ResourceNotFoundError."""
        clean_id = _require_non_empty(artifact_id, "ArtifactID")
        artifact = self._artifact_repo.get_artifact_by_id(clean_id)
        if artifact is None:
            raise ResourceNotFoundError(f"AnalysisArtifact '{clean_id}' was not found.")
        return artifact

    def list_artifacts_by_run(
        self,
        run_id: str,
        *,
        artifact_type: str | None = None,
    ) -> list[dict[str, Any]]:
        """List AnalysisArtifacts associated with an existing AnalysisRun."""
        clean_run_id = _require_non_empty(run_id, "RunID")
        if self._run_repo.get_run_by_id(clean_run_id) is None:
            raise ResourceNotFoundError(f"AnalysisRun '{clean_run_id}' was not found.")

        clean_type = _require_non_empty(artifact_type, "ArtifactType") if artifact_type is not None else None
        return self._artifact_repo.list_artifacts_by_run(clean_run_id, artifact_type=clean_type)

    def list_artifacts(
        self,
        *,
        artifact_type: str | None = None,
        limit: int | None = None,
        offset: int = 0,
    ) -> list[dict[str, Any]]:
        """List AnalysisArtifact metadata records across runs."""
        clean_type = _require_non_empty(artifact_type, "ArtifactType") if artifact_type is not None else None
        if limit is not None and limit < 1:
            raise ValidationError("limit must be at least 1.")
        if offset < 0:
            raise ValidationError("offset must be non-negative.")
        return self._artifact_repo.list_artifacts(artifact_type=clean_type, limit=limit, offset=offset)

    def delete_artifact(self, artifact_id: str) -> None:
        """Delete an AnalysisArtifact metadata record by ArtifactID."""
        clean_id = _require_non_empty(artifact_id, "ArtifactID")
        deleted = self._artifact_repo.delete_artifact(clean_id)
        if not deleted:
            raise ResourceNotFoundError(f"AnalysisArtifact '{clean_id}' was not found.")
