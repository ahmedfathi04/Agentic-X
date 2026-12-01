"""Service Layer for ProviderConfiguration metadata workflows."""

from typing import Any
import uuid

from app.database.connection import DatabaseConstraintError, DatabaseError
from app.repositories.provider_repository import ProviderRepository
from app.services.exceptions import (
    ConflictError,
    ResourceNotFoundError,
    ServiceError,
    ValidationError,
    require_non_empty,
)

_SAFE_PROVIDER_FIELDS: tuple[str, ...] = (
    "ProviderConfigID",
    "DisplayName",
    "ProviderType",
    "IsEnabled",
    "CreatedAt",
    "UpdatedAt",
)
_require_non_empty = require_non_empty


def _sanitize_provider(record: dict[str, Any]) -> dict[str, Any]:
    """Project only confirmed non-secret ERD attributes onto returned provider data."""
    return {field: record.get(field) for field in _SAFE_PROVIDER_FIELDS}


class ProviderService:
    """Business workflows for the independent ProviderConfiguration entity."""

    def __init__(self, provider_repo: ProviderRepository | None = None) -> None:
        self._provider_repo = provider_repo if provider_repo is not None else ProviderRepository()

    def create_provider(
        self,
        display_name: str,
        provider_type: str,
        *,
        is_enabled: bool = True,
        provider_config_id: str | None = None,
    ) -> dict[str, Any]:
        """Create a ProviderConfiguration record using only confirmed non-secret metadata."""
        clean_name = _require_non_empty(display_name, "DisplayName")
        clean_type = _require_non_empty(provider_type, "ProviderType")
        if not isinstance(is_enabled, bool):
            raise ValidationError("IsEnabled must be a boolean.")
        resolved_id = (
            _require_non_empty(provider_config_id, "ProviderConfigID")
            if provider_config_id is not None
            else str(uuid.uuid4())
        )

        try:
            created = self._provider_repo.create_provider(
                resolved_id,
                clean_name,
                clean_type,
                is_enabled=is_enabled,
            )
        except DatabaseConstraintError as exc:
            raise ConflictError(f"ProviderConfiguration '{resolved_id}' already exists.") from exc
        except DatabaseError as exc:
            raise ServiceError("Failed to create provider configuration.") from exc
        return _sanitize_provider(created)

    def get_provider(self, provider_config_id: str) -> dict[str, Any]:
        """Retrieve a sanitized ProviderConfiguration by ID or raise ResourceNotFoundError."""
        clean_id = _require_non_empty(provider_config_id, "ProviderConfigID")
        provider = self._provider_repo.get_provider_by_id(clean_id)
        if provider is None:
            raise ResourceNotFoundError(f"ProviderConfiguration '{clean_id}' was not found.")
        return _sanitize_provider(provider)

    def list_providers(
        self,
        *,
        provider_type: str | None = None,
        is_enabled: bool | None = None,
    ) -> list[dict[str, Any]]:
        """List sanitized ProviderConfiguration records with optional filters."""
        clean_type = _require_non_empty(provider_type, "ProviderType") if provider_type is not None else None
        if is_enabled is not None and not isinstance(is_enabled, bool):
            raise ValidationError("IsEnabled filter must be a boolean.")
        rows = self._provider_repo.list_providers(provider_type=clean_type, is_enabled=is_enabled)
        return [_sanitize_provider(row) for row in rows]

    def update_provider(
        self,
        provider_config_id: str,
        *,
        display_name: str | None = None,
        provider_type: str | None = None,
        is_enabled: bool | None = None,
    ) -> dict[str, Any]:
        """Update mutable ProviderConfiguration metadata and return sanitized record."""
        clean_id = _require_non_empty(provider_config_id, "ProviderConfigID")
        clean_name = _require_non_empty(display_name, "DisplayName") if display_name is not None else None
        clean_type = _require_non_empty(provider_type, "ProviderType") if provider_type is not None else None
        if is_enabled is not None and not isinstance(is_enabled, bool):
            raise ValidationError("IsEnabled must be a boolean.")

        try:
            updated = self._provider_repo.update_provider(
                clean_id,
                display_name=clean_name,
                provider_type=clean_type,
                is_enabled=is_enabled,
            )
        except DatabaseError as exc:
            raise ServiceError("Failed to update provider configuration.") from exc

        if updated is None:
            raise ResourceNotFoundError(f"ProviderConfiguration '{clean_id}' was not found.")
        return _sanitize_provider(updated)

    def set_provider_enabled(self, provider_config_id: str, is_enabled: bool) -> dict[str, Any]:
        """Enable or disable an existing ProviderConfiguration."""
        return self.update_provider(provider_config_id, is_enabled=is_enabled)

    def delete_provider(self, provider_config_id: str) -> None:
        """Delete a ProviderConfiguration by ProviderConfigID."""
        clean_id = _require_non_empty(provider_config_id, "ProviderConfigID")
        deleted = self._provider_repo.delete_provider(clean_id)
        if not deleted:
            raise ResourceNotFoundError(f"ProviderConfiguration '{clean_id}' was not found.")
