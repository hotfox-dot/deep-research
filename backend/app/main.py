from __future__ import annotations

from contextlib import asynccontextmanager
from typing import AsyncGenerator

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from .api import events_router, runs_router, stream_router, tasks_router
from .services import EventBroadcaster, EventStore, RunManager
from .settings import Settings

settings = Settings()
event_store = EventStore(settings.resolve_roots(), refresh_interval=settings.index_refresh_sec)
broadcaster = EventBroadcaster()
run_manager = RunManager(broadcaster=broadcaster)


@asynccontextmanager
async def lifespan(app: FastAPI) -> AsyncGenerator[None, None]:
    app.state.settings = settings
    app.state.event_store = event_store
    app.state.run_manager = run_manager
    app.state.event_broadcaster = broadcaster
    yield


app = FastAPI(title="Agent Visualizer API", lifespan=lifespan)
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_methods=["*"],
    allow_headers=["*"],
)

app.include_router(runs_router, prefix="/api")
app.include_router(tasks_router, prefix="/api")
app.include_router(events_router, prefix="/api")
app.include_router(stream_router, prefix="/api")
