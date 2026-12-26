"""Start the FastAPI research host."""

from __future__ import annotations

from collections.abc import AsyncIterator, Awaitable, Callable
from contextlib import asynccontextmanager

from fastapi import FastAPI, Request
from fastapi.responses import Response

from apis.callbacks.router import router as callbacks_router
from apis.experiments.router import router as experiments_router
from apis.health.router import router as health_router
from apis.tasks.router import router as tasks_router
from core.config import load_settings
from core.db import connect, init_schema
from core.logging import configure, get_logger

settings = load_settings()
configure(settings.log_dir)


@asynccontextmanager
async def lifespan(app: FastAPI) -> AsyncIterator[None]:
    conn = connect(settings.db_path)
    init_schema(conn)
    app.state.settings = settings
    app.state.db = conn
    get_logger().info("research db ready at %s", settings.db_path)
    try:
        yield
    finally:
        conn.close()
        get_logger().info("research db closed")


app = FastAPI(title="Argentum Research", version="1.1.0", lifespan=lifespan)


@app.middleware("http")
async def log_request(
    request: Request,
    call_next: Callable[[Request], Awaitable[Response]],
) -> Response:
    try:
        response = await call_next(request)
    except Exception:
        get_logger().error("%s %s -> 500", request.method, request.url.path)
        raise
    status = response.status_code
    line = "%s %s -> %s" % (request.method, request.url.path, status)
    logger = get_logger()
    if status >= 500:
        logger.error(line)
    elif status >= 400:
        logger.warning(line)
    else:
        logger.info(line)
    return response


app.include_router(health_router)
app.include_router(tasks_router)
app.include_router(experiments_router)
app.include_router(callbacks_router)


if __name__ == "__main__":
    import uvicorn

    uvicorn.run("main:app", host=settings.host, port=settings.port, reload=False)
