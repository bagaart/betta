import asyncio
import json
import logging
import time
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI, HTTPException, WebSocket, WebSocketDisconnect
from fastapi.responses import FileResponse

from backend.config import AppConfig
from backend.models import (
    Scanner,
    PositioningModeRequest,
    PositioningModeResponse,
)
from backend.mqtt import MQTTAdapter
from backend.positioning.positioning_manager import PositioningManager
from backend.positioning.trilateration_solver import TrilaterationSolver
from backend.positioning.zone_positioner import ZonePositioner
from backend.services.detection_service import DetectionService
from backend.storage.map_layout import LayoutConflict, LayoutUpdate, MapLayout, PositionUpdate, ScannerUpdate
from backend.storage.tag_storage import TagStore
from backend.positioning.measurement_buffer import MeasurementBuffer
from backend.positioning.trilateration_positioner import TrilaterationPositioner
from backend.positioning.rssi_filter import RSSIFilter
from backend.positioning.rssi_distance import RSSIDistanceEstimator

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s | %(levelname)s | %(name)s | %(message)s",
    force=True,
)

logger = logging.getLogger(__name__)

BASE_DIR = Path(__file__).resolve().parent
DATA_DIR = BASE_DIR / 'data'
FRONTEND_DIR = BASE_DIR.parent / "frontend"
MAP_WIDTH = 20
MAP_HEIGHT = 10

def load_config() -> AppConfig:
    with open(DATA_DIR / 'scanners.json', encoding="utf-8") as f:
        scanners = json.load(f)

    with open(DATA_DIR / 'zones.json', encoding="utf-8") as f:
        zones = json.load(f)

    with open(DATA_DIR / 'scanner_zone_mapping.json', encoding="utf-8") as f:
        mappings = json.load(f)

    return AppConfig(
        scanners=scanners,
        zones=zones,
        mappings=mappings,
    )


def create_trilateration_positioner(scanners):
    measurement_buffer = MeasurementBuffer(
        window_seconds=2.0,
        max_measurements=100,
    )

    rssi_filter = RSSIFilter(
        window_size=5,
        alpha=0.3,
        outlier_threshold_db=8.0,
        mad_multiplier=3.0,
    )

    distance_estimator = RSSIDistanceEstimator(
        config_path=DATA_DIR / "scanner_calibration.json"
    )

    solver = TrilaterationSolver(
        min_scanners=3,
        max_iterations=100,
        tolerance=1e-6,
        huber_delta=0.5,
    )

    return TrilaterationPositioner(
        scanners=scanners,
        measurement_buffer=measurement_buffer,
        distance_estimator=distance_estimator,
        rssi_filter=rssi_filter,
        solver=solver,
    )

async def cleanup_loop(tag_store: TagStore):
    while True:
        tag_store.cleanup_expired()
        await asyncio.sleep(0.5)

@asynccontextmanager
async def lifespan(app: FastAPI):
    config = load_config()
    app.state.map_layout = MapLayout(
        DATA_DIR / "map_layout.sqlite3", config.zones, config.mappings,
        scanners=config.scanners, width=MAP_WIDTH, height=MAP_HEIGHT,
    )
    _, zones, mappings, _ = app.state.map_layout.load()

    zone_positioner = ZonePositioner(
        zones=zones,
        mappings=mappings,
    )

    trilateration_positioner = create_trilateration_positioner(
        scanners=app.state.map_layout.get_scanners(),
    )

    positioning_manager = PositioningManager(
        positioners={
            "zone": zone_positioner,
            "trilateration": trilateration_positioner,
        },
        initial_mode="zone",
    )

    tag_store = TagStore()

    detection_service = DetectionService(
        positioner=positioning_manager,
        tag_store=tag_store,
    )

    mqtt_adapter = MQTTAdapter(
        handler=detection_service.handle_detection,
    )

    app.state.tag_store = tag_store
    app.state.positioning_manager = positioning_manager

    mqtt_task = asyncio.create_task(mqtt_adapter.run())
    cleanup_task = asyncio.create_task(cleanup_loop(tag_store))

    logger.info("Backend started")

    try:
        yield
    finally:
        logger.info("Stopping backend")

        mqtt_task.cancel()
        cleanup_task.cancel()

        await asyncio.gather(
            mqtt_task,
            cleanup_task,
            return_exceptions=True,
        )

        logger.info("Backend stopped")


app = FastAPI(lifespan=lifespan)

@app.get("/api/scanners", response_model=list[Scanner])
def get_scanners():
    return app.state.map_layout.get_scanners()

@app.get("/api/admin/scanners")
def get_scanner_layout():
    return app.state.map_layout.get_scanner_layout()


@app.put("/api/admin/scanners")
async def save_scanner_layout(update: ScannerUpdate):
    try:
        layout = app.state.map_layout.save_scanner_layout(update)
    except LayoutConflict:
        raise HTTPException(409, "Конфигурация уже изменилась. Отмените правки и загрузите её снова.")
    except ValueError as error:
        raise HTTPException(422, str(error)) from error

    manager: PositioningManager = app.state.positioning_manager
    manager.register_positioner(
        "zone", ZonePositioner(zones=layout["zones"], mappings=layout["bindings"]),
    )
    trilateration = manager.positioners["trilateration"]
    if trilateration.scanners != {
        scanner.id: scanner for scanner in layout["scanners"]
    }:
        manager.register_positioner(
            "trilateration",
            create_trilateration_positioner(layout["scanners"]),
        )
    return layout


@app.get("/api/map")
async def get_map():
    return {
        "id": "main-map",
        "name": "Main map",
        "width": MAP_WIDTH,
        "height": MAP_HEIGHT,
        "file": "/api/map/file",
    }

@app.get("/api/zones")
def get_zones():
    return app.state.map_layout.load()[1]


@app.get("/api/map/layout")
def get_layout():
    revision, zones, mappings, floors = app.state.map_layout.load()
    return {"revision": revision, "zones": zones, "bindings": mappings, "floors": floors}


@app.put("/api/map/layout")
async def save_layout(update: LayoutUpdate | PositionUpdate):
    try:
        revision, zones, mappings, floors = app.state.map_layout.save(
            update, width=MAP_WIDTH, height=MAP_HEIGHT
        )
    except LayoutConflict:
        raise HTTPException(409, "Карта уже изменилась. Отмените правки и откройте редактор снова.")
    except ValueError as error:
        raise HTTPException(422, str(error)) from error
    app.state.positioning_manager.register_positioner(
        "zone", ZonePositioner(zones=zones, mappings=mappings),
    )
    return {"revision": revision, "zones": zones, "bindings": mappings, "floors": floors}


@app.get("/api/map/file")
async def get_map_file():
    map_path = DATA_DIR / "map.svg"

    logger.info(f"Map path: {map_path}")
    logger.info(f"Map exists: {map_path.exists()}")

    return FileResponse(
        map_path,
        media_type="image/svg+xml",
        headers={"Cache-Control": "no-cache"},
    )

@app.websocket("/ws/tags")
async def tags_websocket(websocket: WebSocket):
    await websocket.accept()
    logger.info("WebSocket client connected")

    try:
        while True:
            tag_store: TagStore = app.state.tag_store

            tags = [
                tag.model_dump()
                for tag in tag_store.get_all_tags()
            ]

            message = {
                "type": "tags_update",
                "timestamp": time.time(),
                "tags": tags,
            }

            await websocket.send_json(message)
            await asyncio.sleep(0.2)

    except WebSocketDisconnect:
        logger.info("WebSocket client disconnected")


@app.get("/")
async def index():
    return FileResponse(
        FRONTEND_DIR / "index.html",
        headers={"Cache-Control": "no-cache"},
    )


@app.get("/admin")
async def scanner_admin():
    return FileResponse(FRONTEND_DIR / "admin.html", headers={"Cache-Control": "no-cache"})


@app.get("/admin.css")
async def scanner_admin_style():
    return FileResponse(
        FRONTEND_DIR / "css" / "admin.css", headers={"Cache-Control": "no-cache"},
    )


@app.get("/style.css")
async def style():
    return FileResponse(
        FRONTEND_DIR / "css" / "style.css",
        headers={"Cache-Control": "no-cache"},
    )


@app.get("/js/{filename}")
async def javascript(filename: str):
    return FileResponse(
        FRONTEND_DIR / "js" / filename,
        headers={"Cache-Control": "no-cache"},
    )

@app.get(
    "/api/positioning/mode",
    response_model=PositioningModeResponse,
)
async def get_positioning_mode():
    manager: PositioningManager = app.state.positioning_manager

    return PositioningModeResponse(
        mode=manager.mode,
        available_modes=list(manager.positioners.keys()),
    )

@app.post(
    "/api/positioning/mode",
    response_model=PositioningModeResponse,
)
async def set_positioning_mode(request: PositioningModeRequest):
    manager: PositioningManager = app.state.positioning_manager

    manager.set_mode(request.mode)

    logger.info(
        "Positioning mode changed to: %s",
        manager.mode,
    )

    return PositioningModeResponse(
        mode=manager.mode,
        available_modes=list(manager.positioners.keys()),
    )