"""Application-level errors that are turned into JSON responses."""


class AppError(Exception):
    """An expected error with an HTTP status and a human-readable message."""

    def __init__(self, message, status=400, details=None):
        super().__init__(message)
        self.message = message
        self.status = status
        self.details = details
