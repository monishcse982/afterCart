from http import HTTPStatus

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from starlette.exceptions import HTTPException


class ApplicationError(Exception):
    """Base class for expected application-level failures."""

    code = "application_error"
    status_code = HTTPStatus.INTERNAL_SERVER_ERROR

    def __init__(
        self,
        message: str,
        *,
        details: dict[str, str] | None = None,
    ) -> None:
        self.details = details or {}
        super().__init__(message)


class TestConfigurationError(Exception):
    code = "test_configuration_error"

    def __init__(
        self,
        message: str,
        *,
        details: dict[str, str] | None = None,
    ) -> None:
        self.details = details or {}
        super().__init__(message)


class UnauthorizedError(ApplicationError):
    code = "unauthorized"
    status_code = HTTPStatus.UNAUTHORIZED

    def __init__(
        self,
        *,
        message: str,
    ) -> None:
        super().__init__(message)


class ForbiddenError(ApplicationError):
    code = "forbidden"
    status_code = HTTPStatus.FORBIDDEN

    def __init__(self) -> None:
        super().__init__("You do not have access to this link")


class ShortCodeConflictError(ApplicationError):
    code = "short_code_already_exists"
    status_code = HTTPStatus.BAD_REQUEST

    def __init__(self, short_code: str) -> None:
        self.short_code = short_code
        super().__init__(
            "Short code already exists",
            details={"short_code": short_code},
        )


class ResourceNotFoundError(ApplicationError):
    code = "resource_not_found"
    status_code = HTTPStatus.NOT_FOUND

    def __init__(self, *, resource: str, identifier: str) -> None:
        self.resource = resource
        self.identifier = identifier
        super().__init__(
            f"{resource} not found",
            details={
                "resource": resource,
                "identifier": identifier,
            },
        )


class ConflictError(ApplicationError):
    code = "conflict"
    status_code = HTTPStatus.CONFLICT

    def __init__(self, message: str) -> None:
        super().__init__(message)


class ResourceGoneError(ApplicationError):
    status_code = HTTPStatus.GONE

    def __init__(
        self,
        *,
        resource: str,
        identifier: str,
        reason: str,
        code: str = "resource_gone",
    ) -> None:
        self.resource = resource
        self.identifier = identifier
        self.reason = reason
        self.code = code
        super().__init__(
            reason,
            details={
                "resource": resource,
                "identifier": identifier,
            },
        )


async def handle_application_error(
    request: Request, exc: ApplicationError
) -> JSONResponse:
    is_server_error = exc.status_code >= HTTPStatus.INTERNAL_SERVER_ERROR
    return JSONResponse(
        status_code=exc.status_code,
        content={
            "error": {
                "code": exc.code,
                "message": "Internal server error" if is_server_error else str(exc),
                "details": {} if is_server_error else exc.details,
            }
        },
        headers={"WWW-Authenticate": "Bearer"}
        if exc.status_code == HTTPStatus.UNAUTHORIZED
        else None,
    )


async def handle_test_configuration_error(
    request: Request, exc: TestConfigurationError
) -> JSONResponse:
    return JSONResponse(
        status_code=HTTPStatus.INTERNAL_SERVER_ERROR,
        content={
            "error": {
                "code": exc.code,
                "message": "Internal server error",
                "details": {},
            }
        },
    )


async def handle_http_error(request: Request, exc: HTTPException) -> JSONResponse:
    try:
        phrase = HTTPStatus(exc.status_code).phrase
    except ValueError:
        phrase = "Request failed"
    message = exc.detail if isinstance(exc.detail, str) else phrase
    if exc.status_code >= HTTPStatus.INTERNAL_SERVER_ERROR:
        message = "Internal server error"
    return JSONResponse(
        status_code=exc.status_code,
        content={
            "error": {
                "code": phrase.lower().replace(" ", "_"),
                "message": message,
                "details": exc.detail if isinstance(exc.detail, dict) else {},
            }
        },
        headers=exc.headers,
    )


async def handle_validation_error(
    request: Request, exc: RequestValidationError
) -> JSONResponse:
    fields = [
        {"field": ".".join(str(part) for part in error["loc"]), "message": error["msg"]}
        for error in exc.errors()
    ]
    return JSONResponse(
        status_code=HTTPStatus.UNPROCESSABLE_ENTITY,
        content={
            "error": {
                "code": "validation_error",
                "message": "Request validation failed",
                "details": {"fields": fields},
            }
        },
    )


def register_exception_handlers(app: FastAPI) -> None:
    app.add_exception_handler(ApplicationError, handle_application_error)
    app.add_exception_handler(TestConfigurationError, handle_test_configuration_error)
    app.add_exception_handler(HTTPException, handle_http_error)
    app.add_exception_handler(RequestValidationError, handle_validation_error)
