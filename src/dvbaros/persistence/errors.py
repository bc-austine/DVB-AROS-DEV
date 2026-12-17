"""Persistence errors with explicit, non-silent failure behaviour."""


class PersistenceError(Exception):
    """Base class for local persistence failures."""


class DuplicateRecordError(PersistenceError):
    """Raised when a record with the same stable ID already exists."""


class RecordNotFoundError(PersistenceError):
    """Raised when a requested record does not exist."""


class SchemaVersionError(PersistenceError):
    """Raised when the local database schema version is unsupported."""
