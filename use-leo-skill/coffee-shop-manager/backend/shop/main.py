"""Application entry point: API routes plus the built frontend."""
import logging
import sqlite3
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI, HTTPException, Request
from fastapi.responses import FileResponse, JSONResponse

from . import auth, customer, manager, staff, stock
from .db import init_db

DIST = Path(__file__).resolve().parents[2] / "frontend" / "dist"


@asynccontextmanager
async def lifespan(_: FastAPI):
    init_db()
    yield


app = FastAPI(title="Tin Cup", lifespan=lifespan)
for module in (auth, customer, manager, staff, stock):
    app.include_router(module.router)


@app.exception_handler(sqlite3.Error)
def database_error(_: Request, error: sqlite3.Error):
    # write() has already rolled back. Answering here also keeps the connection usable.
    logging.getLogger("uvicorn.error").error("Database error", exc_info=error)
    return JSONResponse({"detail": "Nothing was saved. Try again."}, status_code=503)


@app.middleware("http")
async def headers(request: Request, call_next):
    response = await call_next(request)
    # Tracking links carry a secret in the URL, so never send it as a referrer.
    response.headers["Referrer-Policy"] = "no-referrer"
    response.headers["X-Content-Type-Options"] = "nosniff"
    if request.url.path.startswith("/api/"):
        response.headers["Cache-Control"] = "no-store"
    return response


@app.get("/{path:path}", include_in_schema=False)
def frontend(path: str):
    if path == "api" or path.startswith("api/"):
        raise HTTPException(404, "Not found.")
    file = (DIST / path).resolve()
    if path and file.is_relative_to(DIST) and file.is_file():
        return FileResponse(file)
    if not (DIST / "index.html").is_file():
        raise HTTPException(503, "Frontend not built. Run: npm --prefix frontend run build")
    return FileResponse(DIST / "index.html")
