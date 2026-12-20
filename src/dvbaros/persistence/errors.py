"""Persistence errors with explicit, non-silent and redacted failure behaviour."""

from dvbaros.redaction import SafeMessageError


class PersistenceError(SafeMessageError):
    """Base class for local persistence failures."""


class DuplicateRecordError(PersistenceError):
    """Raised when a record with the same stable ID already exists."""


class RecordNotFoundError(PersistenceError):
    """Raised when a requested record does not exist."""


class SchemaVersionError(PersistenceError):
    """Raised when the local database schema version is unsupported."""


class ImmutableExperimentFieldError(PersistenceError):
    """Raised when a write attempts to replace an immutable experiment field.

    Identity, creation metadata and lifecycle state/window columns may only be
    changed through the validated service lifecycle path.
    """
