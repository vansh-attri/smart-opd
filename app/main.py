"""
FastAPI application factory.

Creates the app with the v1 router mounted. Auth middleware can be
added here later without touching route handlers.
"""

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from app.api.v1.router import router as v1_router
from app.core.config import settings


def create_app() -> FastAPI:
    """Create and configure the FastAPI application."""
    app = FastAPI(
        title=settings.APP_NAME,
        debug=settings.DEBUG,
        docs_url="/docs",
        redoc_url="/redoc",
    )

    # CORS — allow the frontend origin to call the API from a browser.
    # FRONTEND_BASE_URL defaults to http://localhost:3000 in dev.
    # In production, replace with the actual deployed frontend origin.
    #
    # allow_credentials=True is required for the session cookie flow:
    # the browser will only send cookies cross-origin when credentials
    # mode is "include" AND the server explicitly allows credentials.
    # This MUST be paired with a specific allow_origins list (not "*") —
    # browsers reject credentialed cross-origin requests to wildcard origins.
    app.add_middleware(
        CORSMiddleware,
        allow_origins=[settings.FRONTEND_BASE_URL],
        allow_credentials=True,
        allow_methods=["GET", "POST", "PATCH", "PUT", "DELETE"],
        allow_headers=["Content-Type"],
    )

    # Mount API routers
    app.include_router(v1_router)

    @app.get("/health")
    def health_check():
        """Basic health check endpoint."""
        return {"status": "ok"}

    return app


app = create_app()
