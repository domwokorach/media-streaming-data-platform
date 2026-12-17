"""HTTP ingestion service. Acknowledge only after the publisher succeeds."""
import logging
import os
from contextlib import asynccontextmanager

from fastapi import FastAPI, HTTPException, Request, status
from fastapi.responses import HTMLResponse, JSONResponse, Response

from .contracts import ViewingEvent
from .dashboard_page import render
from .store import Publisher, PubSubPublisher, SQLitePublisher

logger = logging.getLogger(__name__)


def create_app(publisher: Publisher | None = None) -> FastAPI:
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
        yield

    app = FastAPI(title="Media Streaming Event API", version="0.1.0", lifespan=lifespan)

    @app.get("/", include_in_schema=False)
    def home(request: Request) -> Response:
        # Browsers get the dashboard; API clients keep the JSON status document.
        if "text/html" in request.headers.get("accept", ""):
            return HTMLResponse(render())
        return JSONResponse({
            "application": "Media Streaming Data Platform",
            "status": "operational",
            "version": "0.1.0",
            "documentation": "/docs",
        })

    @app.get("/dashboard", response_class=HTMLResponse, include_in_schema=False)
    def dashboard() -> str:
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
