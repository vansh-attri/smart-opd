"""
FastAPI application factory.

Creates the app with the v1 router mounted. Auth middleware can be
added here later without touching route handlers.
"""

from fastapi import FastAPI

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

    # Mount API routers
    app.include_router(v1_router)

    @app.get("/health")
    def health_check():
        """Basic health check endpoint."""
        return {"status": "ok"}

    return app


app = create_app()
