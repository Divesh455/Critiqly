import logging
import uuid
from contextlib import asynccontextmanager

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse

from app.api.routes import auth, health, tasks, workspaces
from app.core.config import get_settings
from app.core.errors import AppError
from app.core.logging import configure_logging

log = logging.getLogger("critiqly")
MAX_BODY = 100_000


def envelope(status: int, code: str, message: str, details: list | None = None) -> JSONResponse:
    return JSONResponse(
        {
            "error": {
                "code": code,
                "message": message,
                "request_id": str(uuid.uuid4()),
                "details": details or [],
            }
        },
        status_code=status,
    )


@asynccontextmanager
async def lifespan(_: FastAPI):
    settings = get_settings()  # fail fast on bad configuration
    configure_logging(settings.log_level)
    settings.workspace_root.mkdir(parents=True, exist_ok=True)
    settings.artifact_root.mkdir(parents=True, exist_ok=True)
    from app.services.repository_service import process_pending_cleanups

    process_pending_cleanups()
    yield


def create_app() -> FastAPI:
    app = FastAPI(title="Critiqly", version="0.1.0", lifespan=lifespan)
    app.add_middleware(
        CORSMiddleware,
        allow_origins=[get_settings().frontend_origin],
        allow_credentials=True,
        allow_methods=["GET", "POST", "DELETE"],
        allow_headers=["content-type", "authorization", "x-requested-with"],
    )

    @app.middleware("http")
    async def request_guard(request: Request, call_next):
        request_id = request.headers.get("x-request-id") or str(uuid.uuid4())
        if request.method == "POST":
            length = request.headers.get("content-length")
            if length and length.isdigit() and int(length) > MAX_BODY:
                resp = envelope(413, "TOO_LARGE", "Request body is too large")
                resp.headers["X-Request-ID"] = request_id
                return resp
            if len(await request.body()) > MAX_BODY:
                resp = envelope(413, "TOO_LARGE", "Request body is too large")
                resp.headers["X-Request-ID"] = request_id
                return resp
        response = await call_next(request)
        response.headers["X-Request-ID"] = request_id
        response.headers["X-Content-Type-Options"] = "nosniff"
        response.headers["X-Frame-Options"] = "DENY"
        response.headers["Referrer-Policy"] = "strict-origin-when-cross-origin"
        return response

    @app.exception_handler(AppError)
    async def app_error(_: Request, exc: AppError):
        return envelope(exc.status_code, exc.code, exc.message)

    @app.exception_handler(RequestValidationError)
    async def invalid(_: Request, exc: RequestValidationError):
        details = [{"field": ".".join(map(str, e["loc"])), "issue": e["msg"]} for e in exc.errors()]
        return envelope(422, "VALIDATION_ERROR", "The request could not be validated.", details)

    @app.exception_handler(Exception)
    async def unexpected(_: Request, exc: Exception):
        log.error("unhandled error", exc_info=exc)
        return envelope(500, "INTERNAL_ERROR", "Something went wrong.")

    for module in (health, auth, workspaces, tasks):
        app.include_router(module.router, prefix="/api/v1")
    return app


app = create_app()
