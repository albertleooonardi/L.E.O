from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI, HTTPException, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import FileResponse, JSONResponse

from . import auth, customer, manager, staff, stock
from .db import migrate
from .seed import seed

DIST = Path(__file__).resolve().parents[2] / "frontend" / "dist"


@asynccontextmanager
async def lifespan(_: FastAPI):
    migrate()
    seed()
    yield


app = FastAPI(title="Coffee Shop Manager", lifespan=lifespan)
app.include_router(auth.router)
app.include_router(customer.router)
app.include_router(staff.router)
app.include_router(stock.router)
app.include_router(manager.router)


@app.middleware("http")
async def headers(request: Request, call_next):
    response = await call_next(request)
    # Tracking links carry their own access, so they must not leak through Referer.
    response.headers["Referrer-Policy"] = "no-referrer"
    response.headers["X-Content-Type-Options"] = "nosniff"
    if request.url.path.startswith("/api/"):
        response.headers["Cache-Control"] = "no-store"
    return response


@app.exception_handler(RequestValidationError)
async def invalid(_: Request, error: RequestValidationError):
    # Our own validators raise ValueError with a sentence for the user; the rest is generic.
    own = [e["msg"].removeprefix("Value error, ") for e in error.errors() if e["type"] == "value_error"]
    return JSONResponse({"detail": own[0] if own else "Check the details and try again."}, 422)


@app.api_route("/api/{path:path}", methods=["GET", "POST", "PUT", "PATCH", "DELETE"], include_in_schema=False)
def unknown_api(path: str):
    raise HTTPException(404, "Not found.")


@app.get("/{path:path}", include_in_schema=False)
def web(path: str):
    """The built web app. Unknown paths get index.html so client routes can load directly."""
    file = (DIST / path).resolve()
    if path and file.is_relative_to(DIST) and file.is_file():
        return FileResponse(file)
    if not (DIST / "index.html").is_file():
        raise HTTPException(503, "The web app is not built. Run: npm run build in frontend/.")
    return FileResponse(DIST / "index.html", headers={"Cache-Control": "no-cache"})
