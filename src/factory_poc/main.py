from fastapi import FastAPI

from factory_poc.api.routers import health, pages, runs, tasks


def create_app() -> FastAPI:
    app = FastAPI(title="Copilot Factory POC", version="0.1.0")
    app.include_router(health.router, prefix="/api")
    app.include_router(tasks.router, prefix="/api")
    app.include_router(runs.router, prefix="/api")
    app.include_router(pages.router)
    return app


app = create_app()
