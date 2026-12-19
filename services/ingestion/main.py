"""HTTP ingestion service. Acknowledge only after the publisher succeeds."""
import logging
import os
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI, HTTPException, Request, status
from fastapi.responses import FileResponse, HTMLResponse, JSONResponse, Response
from fastapi.staticfiles import StaticFiles

from services.tv import api as tv_api
from services.tv.service import TVService

from .contracts import ViewingEvent
from .dashboard_page import render
from .store import Publisher, PubSubPublisher, SQLitePublisher

logger = logging.getLogger(__name__)
WEB = Path(__file__).resolve().parents[2] / "dashboard" / "web"
DESCRIPTION = """Event ingestion plus a read-only UK TV and streaming API built on TVmaze.

* `/api/v1/tv/*` and `/api/v1/analytics/*` are public and read-only (unless `DASHBOARD_PUBLIC=false`).
* `POST /api/v1/ingestion/refresh` and `/api/v1/admin/*` require an API key (`X-API-Key` or Bearer).
* TVmaze provides schedules and metadata only. Programme ratings are **not** audience viewing figures.
"""


class AssetFiles(StaticFiles):
    """Static assets: content-hashed React chunks are immutable; every other file revalidates (ETag) so a deploy is picked up at once."""

    async def get_response(self, path: str, scope):
        response = await super().get_response(path, scope)
        if response.status_code == 200:
            response.headers["Cache-Control"] = "public, max-age=31536000, immutable" if path.startswith("react/chunks/") else "no-cache"
        return response


def create_app(publisher: Publisher | None = None, tv_service: TVService | None = None) -> FastAPI:
    @asynccontextmanager
    async def lifespan(app: FastAPI):
        backend = os.getenv("EVENT_BACKEND", "sqlite")
        if publisher is not None:
            app.state.publisher = publisher
        elif backend == "pubsub":
            app.state.publisher = PubSubPublisher(os.environ["PUBSUB_TOPIC"])
        elif backend == "sqlite":
            app.state.publisher = SQLitePublisher(os.getenv("SQLITE_PATH", "var/events.db"))
        else:
            raise ValueError(f"unsupported EVENT_BACKEND: {backend}")
        app.state.tv.start_background()        # YouTube poller thread (local / Cloud Run; serverless polls on read)
        try:
            yield
        finally:
            app.state.tv.stop_background()

    app = FastAPI(title="Media Streaming Data Platform API", version="0.2.0", description=DESCRIPTION,
                  lifespan=lifespan)
    tv_api.install(app, tv_service)
    if WEB.is_dir():
        app.mount("/assets", AssetFiles(directory=WEB), name="assets")

    def dashboard_file(request: Request) -> Path | None:
        """The React shell (built by frontend/) unless ?legacy=1 asks for the original vanilla dashboard or no build exists."""
        react = WEB / "react" / "app.html"
        if react.is_file() and "legacy" not in request.query_params:
            return react
        legacy = WEB / "index.html"
        return legacy if legacy.is_file() else None

    @app.get("/", include_in_schema=False)
    def home(request: Request) -> Response:
        # Browsers get the dashboard; API clients keep the JSON status document.
        page = dashboard_file(request)
        if "text/html" in request.headers.get("accept", "") and page:
            return FileResponse(page, media_type="text/html", headers={"Cache-Control": "no-cache"})
        if "text/html" in request.headers.get("accept", ""):
            return HTMLResponse(render())
        return JSONResponse({
            "application": "Media Streaming Data Platform",
            "status": "operational",
            "version": "0.2.0",
            "documentation": "/docs",
        })

    @app.get("/dashboard", response_class=HTMLResponse, include_in_schema=False)
    def dashboard(request: Request) -> Response:
        page = dashboard_file(request)
        if page:
            return FileResponse(page, media_type="text/html", headers={"Cache-Control": "no-cache"})
        return HTMLResponse(render())

    @app.get("/snapshot", response_class=HTMLResponse, include_in_schema=False)
    def snapshot_page() -> str:
        """Previous static snapshot page (synthetic events + bundled schedule), kept for compatibility."""
        return render()

    @app.get("/healthz")
    def health() -> dict:
        return {"status": "ok"}

    @app.post("/v1/events", status_code=status.HTTP_202_ACCEPTED)
    def ingest(event: ViewingEvent, request: Request) -> dict:
        try:
            request.app.state.publisher.publish(event)
        except Exception:
            logger.exception("event publication failed")
            raise HTTPException(status_code=503, detail="event publication unavailable") from None
        logger.info("event_accepted event_id=%s", event.event_id)
        return {"event_id": str(event.event_id), "status": "accepted"}

    return app


app = create_app()
