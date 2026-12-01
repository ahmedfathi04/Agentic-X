"""Application-level exceptions for the X-AgenticDB Service Layer."""


class ServiceError(Exception):
    """Base class for application-level errors raised by services."""


class ResourceNotFoundError(ServiceError):
    """Raised when a requested domain entity does not exist."""


class ValidationError(ServiceError):
    """Raised when input values or entity relationships violate business rules."""


class ConflictError(ServiceError):
    """Raised when an operation conflicts with existing state or uniqueness rules."""


class InvalidStateError(ServiceError):
    """Raised when an entity cannot perform an operation in its current state."""


def require_non_empty(value: str | None, field_name: str) -> str:
    """Validate that a string input is non-empty after stripping whitespace."""
    if value is None or not isinstance(value, str) or not value.strip():
        raise ValidationError(f"{field_name} must be a non-empty string.")
    return value.strip()

