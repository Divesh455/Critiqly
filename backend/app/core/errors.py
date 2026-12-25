class AppError(Exception):
    """An error that is safe to show to the client."""

    status_code = 400
    code = "BAD_REQUEST"

    def __init__(self, message: str):
        super().__init__(message)
        self.message = message


class NotFound(AppError):
    status_code = 404
    code = "NOT_FOUND"


class Unauthorized(AppError):
    status_code = 401
    code = "UNAUTHORIZED"


class Forbidden(AppError):
    status_code = 403
    code = "FORBIDDEN"


class Conflict(AppError):
    status_code = 409
    code = "CONFLICT"


class PatchRejected(AppError):
    code = "PATCH_REJECTED"


class ModelError(AppError):
    status_code = 502
    code = "MODEL_ERROR"


class ToolError(AppError):
    status_code = 502
    code = "TOOL_ERROR"


class UpstreamError(AppError):
    status_code = 502
    code = "UPSTREAM_ERROR"


class NotConfigured(AppError):
    status_code = 503
    code = "NOT_CONFIGURED"
