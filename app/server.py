"""FastAPI Application Server with WebSocket broadcasting."""
import asyncio
from contextlib import asynccontextmanager
from pathlib import Path
from typing import List
from fastapi import FastAPI, WebSocket, WebSocketDisconnect
from fastapi.staticfiles import StaticFiles
from fastapi.templating import Jinja2Templates

from database.db import init_db
from utils.logger import add_log_listener, remove_log_listener, log_event
from automation.engine import automation_engine
from automation.batch import batch_manager


class ConnectionManager:
    """Manages active WebSockets for real-time dashboard updates and log streaming."""

    def __init__(self):
        self.active_connections: List[WebSocket] = []
        self._loop: asyncio.AbstractEventLoop = None

    def set_loop(self, loop: asyncio.AbstractEventLoop):
        self._loop = loop

    async def connect(self, websocket: WebSocket):
        await websocket.accept()
        self.active_connections.append(websocket)
        # Send initial state immediately
        await websocket.send_json({
            "type": "STATE_UPDATE",
            "data": automation_engine.get_status(),
        })
        await websocket.send_json({
            "type": "BATCH_UPDATE",
            "data": batch_manager.get_status(),
        })

    def disconnect(self, websocket: WebSocket):
        if websocket in self.active_connections:
            self.active_connections.remove(websocket)

    async def broadcast_json(self, message: dict):
        for connection in list(self.active_connections):
            try:
                await connection.send_json(message)
            except Exception:
                self.disconnect(connection)

    def broadcast_from_sync(self, message: dict):
        """Thread-safe and async-safe broadcast helper for sync callbacks."""
        if self.active_connections and self._loop and not self._loop.is_closed():
            asyncio.run_coroutine_threadsafe(self.broadcast_json(message), self._loop)


ws_manager = ConnectionManager()

# Directories
BASE_DIR = Path(__file__).resolve().parent
TEMPLATES_DIR = BASE_DIR / "templates"
STATIC_DIR = BASE_DIR / "static"

templates = Jinja2Templates(directory=str(TEMPLATES_DIR))


@asynccontextmanager
async def lifespan(app: FastAPI):
    # Startup
    init_db()
    loop = asyncio.get_running_loop()
    ws_manager.set_loop(loop)

    # Register listeners
    def on_log_event(event_dict):
        ws_manager.broadcast_from_sync({"type": "LOG_EVENT", "data": event_dict})

    def on_state_event(state_dict):
        ws_manager.broadcast_from_sync({"type": "STATE_UPDATE", "data": state_dict})

    def on_batch_event(batch_dict):
        ws_manager.broadcast_from_sync({"type": "BATCH_UPDATE", "data": batch_dict})

    add_log_listener(on_log_event)
    automation_engine.add_state_listener(on_state_event)
    batch_manager.add_listener(on_batch_event)

    log_event("info", "Meta Business Automation Local Server initialized on http://127.0.0.1:8787", step="SERVER")
    yield
    # Shutdown
    remove_log_listener(on_log_event)
    automation_engine.remove_state_listener(on_state_event)
    batch_manager.remove_listener(on_batch_event)


app = FastAPI(title="Meta Business Automation", lifespan=lifespan)

# Mount static files
app.mount("/static", StaticFiles(directory=str(STATIC_DIR)), name="static")

# Import and include routes
from .routes import router
app.include_router(router)
