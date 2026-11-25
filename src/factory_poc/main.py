import base64
import secrets

from fastapi import FastAPI, Request
from fastapi.responses import Response

from factory_poc.api.routers import control, health, pages, runs, tasks


def create_app() -> FastAPI:
    from factory_poc.config import get_settings
    from factory_poc.services import control as run_control
    from factory_poc.services import jobs

    run_control.recover_orphans(get_settings())
    jobs.mark_interrupted(get_settings())
    app = FastAPI(title="Copilot Factory POC", version="0.1.0")
    settings = get_settings()

    @app.middleware("http")
    async def basic_auth(request: Request, call_next):
        if not (settings.ui_user and settings.ui_password) or request.url.path == "/api/health":
            return await call_next(request)
        ok = False
        header = request.headers.get("authorization", "")
        if header.lower().startswith("basic "):
            try:
                user, _, pw = base64.b64decode(header[6:]).decode().partition(":")
                ok = secrets.compare_digest(user, settings.ui_user) & secrets.compare_digest(
                    pw, settings.ui_password
                )
            except Exception:
                ok = False
        if ok:
            return await call_next(request)
        challenge = {"WWW-Authenticate": 'Basic realm="Copilot Factory POC"'}
        return Response("Login required", status_code=401, headers=challenge)

    app.include_router(health.router, prefix="/api")
    app.include_router(tasks.router, prefix="/api")
    app.include_router(runs.router, prefix="/api")
    app.include_router(control.router, prefix="/api")
    app.include_router(pages.router)
    return app


app = create_app()
