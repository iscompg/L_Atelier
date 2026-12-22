"""Liveness is /health. /health/ready says only whether the API can serve requests. /diagnostics is for owners and managers.

No endpoint returns hosts, users, paths, settings or driver messages.
"""
from time import monotonic, perf_counter
from typing import Literal

from fastapi import APIRouter, Request
from fastapi.responses import JSONResponse
from pydantic import BaseModel
from sqlalchemy.exc import SQLAlchemyError

from app import settings
from app.knowledge import MODEL as EMBEDDINGS
from app.llm.ollama import Ollama, ProviderError, model_window

REVISION = "0010"  # the newest migration this code needs
OLLAMA_SECONDS = 3
public = APIRouter(tags=["Health"])
router = APIRouter(tags=["Health"])


@public.get("/health/ready")
def ready(request: Request):
    try:
        with request.app.state.db.connect() as conn:
            current = conn.exec_driver_sql("SELECT version_num FROM alembic_version").scalar()
        ok = current is not None and current >= REVISION
    except SQLAlchemyError:
        ok = False
    return JSONResponse({"status": "ready" if ok else "not_ready"}, status_code=200 if ok else 503)


class Component(BaseModel):
    name: str
    status: Literal["ok", "degraded", "unavailable", "off"]
    detail: str
    milliseconds: float | None = None


class Diagnostics(BaseModel):
    version: str
    components: list[Component]


def model_status():
    began = perf_counter()
    try:
        with model_window(monotonic() + OLLAMA_SECONDS):
            client = Ollama()
            names = {str(m.get("name", "")).removesuffix(":latest") for m in client.request("/api/tags").get("models", []) if isinstance(m, dict)}
    except (ProviderError, TypeError):
        return Component(name="Language model", status="unavailable", detail="Ollama does not answer. The AI Manager still answers from rules; document search is off.")
    missing = [m for m in (client.model, EMBEDDINGS) if m.removesuffix(":latest") not in names]
    return Component(name="Language model", status="degraded" if missing else "ok", milliseconds=round((perf_counter() - began) * 1000, 1),
                     detail="Not installed: " + ", ".join(missing) + "." if missing else f"{client.model} and {EMBEDDINGS} are installed.")


@router.get("/diagnostics", response_model=Diagnostics)
def diagnostics(request: Request):
    conn, began = request.state.conn, perf_counter()
    current = conn.exec_driver_sql("SELECT version_num FROM alembic_version").scalar()
    database = Component(name="Database", status="ok" if current >= REVISION else "degraded", milliseconds=round((perf_counter() - began) * 1000, 1),
                         detail=f"Connected, schema {current}." + ("" if current >= REVISION else " Run the pending migration."))
    # The worker leaves no heartbeat, but a due scan that nobody picked up shows that it is not running.
    late = conn.exec_driver_sql("SELECT enabled,extract(epoch FROM clock_timestamp()-next_run)::int FROM monitor_config WHERE restaurant_id=%s",
                                (request.state.restaurant_id,)).first()
    if late is None or not late[0]:
        worker = Component(name="Monitoring worker", status="off", detail="Background scans are turned off for this restaurant.")
    elif late[1] > 120:
        worker = Component(name="Monitoring worker", status="unavailable", detail=f"A scan has been due for {late[1] // 60} minutes. The worker is probably not running.")
    else:
        worker = Component(name="Monitoring worker", status="ok", detail="Scans are on schedule.")
    found = settings.problems(conn)
    production = settings.environment() == "production"
    config = Component(name="Configuration", status="degraded" if found and production else "ok",
                       detail=("Production mode. " if production else "Development mode. ") + (" ".join(found) if found else "No unsafe setting found."))
    return Diagnostics(version=request.app.version, components=[Component(name="API", status="ok", detail="Answering."), database, model_status(), worker, config])
