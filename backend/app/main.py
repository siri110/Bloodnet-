from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI, WebSocket, WebSocketDisconnect
from fastapi.middleware.cors import CORSMiddleware

from app.api import alerts, auth, dashboard, donors, hospitals, inventory, ml, notifications, optimization, reports, requests, transfers
from app.core.config import get_settings
from app.core.ws import manager
from app.database.session import Base, engine
from app.seed import seed_if_empty

settings = get_settings()


@asynccontextmanager
async def lifespan(_: FastAPI):
    Base.metadata.create_all(bind=engine)
    seed_if_empty()
    yield


app = FastAPI(
    title="BloodNet API",
    description="Predictive blood shortage management and optimization. Demo/sample data is labelled as sample.",
    version="1.0.0",
    lifespan=lifespan,
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.cors_origin_list or ["http://localhost:3000"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

app.include_router(auth.router)
app.include_router(dashboard.router)
app.include_router(hospitals.router)
app.include_router(inventory.router)
app.include_router(ml.router)
app.include_router(alerts.router)
app.include_router(optimization.router)
app.include_router(requests.router)
app.include_router(reports.router)
app.include_router(notifications.router)
app.include_router(donors.router)
app.include_router(transfers.router)


@app.get("/api/health")
def health():
    return {"status": "ok", "service": "BloodNet"}


@app.websocket("/ws/inventory")
async def inventory_ws(websocket: WebSocket):
    await manager.connect(websocket)
    try:
        while True:
            await websocket.receive_text()
    except WebSocketDisconnect:
        manager.disconnect(websocket)
