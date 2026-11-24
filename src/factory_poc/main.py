from fastapi import FastAPI

from factory_poc.api.routers import control, health, pages, runs, tasks


def create_app() -> FastAPI:
    from factory_poc.config import get_settings
    from factory_poc.services import control as run_control
    from factory_poc.services import jobs

    run_control.recover_orphans(get_settings())
    jobs.mark_interrupted(get_settings())
    app = FastAPI(title="Copilot Factory POC", version="0.1.0")
    app.include_router(health.router, prefix="/api")
    app.include_router(tasks.router, prefix="/api")
    app.include_router(runs.router, prefix="/api")
    app.include_router(control.router, prefix="/api")
    app.include_router(pages.router)
    return app


app = create_app()
