from contextlib import asynccontextmanager
from typing import Any

from asgi_correlation_id import CorrelationIdMiddleware
from fastapi import FastAPI, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from scalar_fastapi import add_scalar_reference

from app.api.routes.internal_order import router as internal_order_router
from app.api.routes.order import router as order_router
from app.api.routes.policy import router as policy_router
from app.api.routes.resolution import router as resolution_router
from app.api.routes.user import router as user_router
from app.core.config import settings
from app.core.exceptions import register_exception_handlers
from app.core.log_config import setup_logging
from app.db.session import close_db, init_db
from app.db.session import status_check as database_status_check


@asynccontextmanager
async def lifespan(app: FastAPI):
    setup_logging()
    await init_db()
    try:
        yield
    finally:
        await close_db()


app = FastAPI(
    title="Aftercart",
    lifespan=lifespan,
    docs_url=None,
    redoc_url=None,
)
add_scalar_reference(app, route="/docs")
register_exception_handlers(app)

# noinspection PyTypeChecker
app.add_middleware(
    CORSMiddleware,
    allow_origins=[
        origin.strip() for origin in settings.cors_origins.split(",") if origin.strip()
    ],
    allow_methods=["GET", "POST", "PATCH", "DELETE"],
    allow_headers=[
        "Authorization",
        "Content-Type",
        "X-Correlation-ID",
        "Idempotency-Key",
    ],
    expose_headers=["X-Correlation-ID"],
)
# noinspection PyTypeChecker
app.add_middleware(
    CorrelationIdMiddleware,
    header_name="X-Correlation-ID",
)


@app.get("/health/ready")
async def health() -> dict[str, Any]:
    database = await database_status_check()
    checks = {
        "database": database is True,
    }
    response = {
        "status": "ready" if all(checks.values()) else "not_ready",
        "checks": {
            name: "ok" if passed else "unavailable" for name, passed in checks.items()
        },
    }
    if response["status"] != "ready":
        raise HTTPException(status_code=503, detail=response)
    return response


@app.get("/health/live")
async def live() -> dict[str, str]:
    return {"status": "ok"}


app.include_router(user_router, prefix="/api/v1")
app.include_router(order_router, prefix="/api/v1")
app.include_router(policy_router, prefix="/api/v1")
app.include_router(resolution_router, prefix="/api/v1")
app.include_router(internal_order_router)
