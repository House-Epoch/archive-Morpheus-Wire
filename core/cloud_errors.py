"""Shared cloud request error contract for persistence and observability."""

class SupabaseRequestError(RuntimeError):
    """Supabase request failed with an HTTP status after retries.

    Subclasses RuntimeError so every existing ``except RuntimeError`` /
    ``except Exception`` caller keeps working; carries the final
    ``status_code`` so upload paths can make status-specific decisions
    (e.g. the storage-400 re-read-and-retry in persistence/assets/core.py)
    without parsing the message string.
    """

    def __init__(self, message: str, *, status_code: int | None = None,
                 database_code: str | None = None, postgrest_code: str | None = None) -> None:
        super().__init__(message)
        self.status_code = status_code
        self.database_code = (database_code if isinstance(database_code, str) and len(database_code) == 5
            and database_code.isascii() and database_code.isalnum() else None)
        self.postgrest_code = (postgrest_code if isinstance(postgrest_code, str)
            and len(postgrest_code) == 8 and postgrest_code.startswith('PGRST')
            and postgrest_code[5:].isascii() and postgrest_code[5:].isdigit() else None)
