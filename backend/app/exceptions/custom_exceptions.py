from typing import Any, Dict, Optional

class BaseAppException(Exception):
    """Base exception for all domain and system exceptions in the platform."""
    def __init__(
        self,
        message: str,
        error_code: str = "INTERNAL_SERVER_ERROR",
        status_code: int = 500,
        details: Optional[Dict[str, Any]] = None
    ):
        super().__init__(message)
        self.message = message
        self.error_code = error_code
        self.status_code = status_code
        self.details = details or {}


class ValidationError(BaseAppException):
    """Exception raised when input validation fails."""
    def __init__(self, message: str, details: Optional[Dict[str, Any]] = None):
        super().__init__(
            message=message,
            error_code="VALIDATION_ERROR",
            status_code=422,
            details=details
        )


class AuthenticationError(BaseAppException):
    """Exception raised when authentication fails or is missing."""
    def __init__(self, message: str, details: Optional[Dict[str, Any]] = None):
        super().__init__(
            message=message,
            error_code="AUTHENTICATION_ERROR",
            status_code=401,
            details=details
        )


class AuthorizationError(BaseAppException):
    """Exception raised when a user does not have permission to access a resource."""
    def __init__(self, message: str, details: Optional[Dict[str, Any]] = None):
        super().__init__(
            message=message,
            error_code="AUTHORIZATION_ERROR",
            status_code=403,
            details=details
        )


class NotFoundError(BaseAppException):
    """Exception raised when a requested resource is not found."""
    def __init__(self, message: str, details: Optional[Dict[str, Any]] = None):
        super().__init__(
            message=message,
            error_code="RESOURCE_NOT_FOUND",
            status_code=404,
            details=details
        )


class StorageError(BaseAppException):
    """Exception raised when storage upload, download, or management fails."""
    def __init__(self, message: str, details: Optional[Dict[str, Any]] = None):
        super().__init__(
            message=message,
            error_code="STORAGE_ERROR",
            status_code=500,
            details=details
        )


class QueueError(BaseAppException):
    """Exception raised when a queue task dispatch or cancellation fails."""
    def __init__(self, message: str, details: Optional[Dict[str, Any]] = None):
        super().__init__(
            message=message,
            error_code="QUEUE_ERROR",
            status_code=500,
            details=details
        )


class DatabaseError(BaseAppException):
    """Exception raised when database operations fail."""
    def __init__(self, message: str, details: Optional[Dict[str, Any]] = None):
        super().__init__(
            message=message,
            error_code="DATABASE_ERROR",
            status_code=500,
            details=details
        )


class ConfigurationError(BaseAppException):
    """Exception raised when system configurations are invalid."""
    def __init__(self, message: str, details: Optional[Dict[str, Any]] = None):
        super().__init__(
            message=message,
            error_code="CONFIGURATION_ERROR",
            status_code=500,
            details=details
        )


class ExternalServiceError(BaseAppException):
    """Exception raised when third-party downstream APIs fail."""
    def __init__(self, message: str, details: Optional[Dict[str, Any]] = None):
        super().__init__(
            message=message,
            error_code="EXTERNAL_SERVICE_ERROR",
            status_code=502,
            details=details
        )


class InvalidStateTransitionError(BaseAppException):
    """Exception raised when a job state transition violates the state machine rules."""
    def __init__(self, message: str, details: Optional[Dict[str, Any]] = None):
        super().__init__(
            message=message,
            error_code="INVALID_STATE_TRANSITION",
            status_code=400,
            details=details
        )


class AdapterUnavailableError(ExternalServiceError):
    """Exception raised when a model adapter is unconfigured or unavailable."""
    def __init__(self, message: str, details: Optional[Dict[str, Any]] = None):
        super().__init__(message=message, details=details)
        self.error_code = "ADAPTER_UNAVAILABLE"
        self.status_code = 503


class RenderError(ExternalServiceError):
    """Exception raised when video rendering or composition fails."""
    def __init__(self, message: str, details: Optional[Dict[str, Any]] = None):
        super().__init__(message=message, details=details)
        self.error_code = "RENDER_ERROR"
        self.status_code = 500


class CircuitOpenError(ExternalServiceError):
    """Exception raised when calls to a provider are blocked by an open circuit breaker."""
    def __init__(self, message: str, details: Optional[Dict[str, Any]] = None):
        super().__init__(message=message, details=details)
        self.error_code = "CIRCUIT_OPEN"
        self.status_code = 503


class BudgetExceededError(BaseAppException):
    """Exception raised when projected spend would breach a configured cap.

    Deliberately raised BEFORE any paid work is dispatched. A CostLedger entry only
    records money that has already left the account; on a paid lane a single runaway
    campaign can bill four figures, so the cap has to reject up front rather than
    report after the fact.
    """
    def __init__(self, message: str, details: Optional[Dict[str, Any]] = None):
        super().__init__(
            message=message,
            error_code="BUDGET_EXCEEDED",
            status_code=402,  # Payment Required — the same code the provider returns
            details=details
        )

