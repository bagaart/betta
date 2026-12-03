import json
import math
import re
import sqlite3
from contextlib import closing
from pathlib import Path

from pydantic import BaseModel, Field, FiniteFloat

from backend.models import (
    DEFAULT_FLOOR_ID, Floor, Position, RectangleShape, RoomPoint, Scanner, ScannerZoneMapping, Zone,
)
from backend.room_geometry import contains_table, valid_outline


class TablePosition(BaseModel):
    x: FiniteFloat
    y: FiniteFloat


class PositionUpdate(BaseModel):
    revision: int = Field(ge=0)
    positions: dict[str, TablePosition]


class LayoutUpdate(BaseModel):
    revision: int = Field(ge=0)
    zones: list[Zone]
    floors: list[Floor] | None = None


class ScannerUpdate(BaseModel):
    revision: int = Field(ge=0)
    scanners: list[Scanner]
    bindings: list[ScannerZoneMapping]


class LayoutConflict(Exception):
    pass


class MapLayout:
    def __init__(
        self, path: Path, zones: list[Zone], mappings: list[ScannerZoneMapping],
        *, scanners: list[Scanner] | None = None, width: float = 20, height: float = 10
    ):
        self.path = path
        with closing(self._connect()) as db, db:
            db.execute("BEGIN IMMEDIATE")
            db.execute("""
                CREATE TABLE IF NOT EXISTS layout_revision (
                    id INTEGER PRIMARY KEY CHECK (id = 1),
                    revision INTEGER NOT NULL
                )
            """)
            db.execute("INSERT OR IGNORE INTO layout_revision VALUES (1, 0)")
            if not db.execute("SELECT 1 FROM sqlite_master WHERE name = 'scanners'").fetchone():
                db.execute("""
                    CREATE TABLE scanners (
                        id TEXT PRIMARY KEY,
                        name TEXT NOT NULL,
                        x REAL NOT NULL,
                        y REAL NOT NULL,
                        scanner_range REAL NOT NULL CHECK (scanner_range > 0)
                    )
                """)
                self._write_scanners(db, scanners or [])
            db.execute("""
                CREATE TABLE IF NOT EXISTS floors (
                    id TEXT PRIMARY KEY,
                    name TEXT NOT NULL,
                    outline TEXT NOT NULL,
                    display_order INTEGER NOT NULL
                )
            """)
            if not self._read_floors(db):
                self._write_floors(db, [Floor(
                    id=DEFAULT_FLOOR_ID, name="Этаж 1",
                    outline=[RoomPoint(x=x, y=y) for x, y in (
                        (0, 0), (width, 0), (width, height), (0, height),
                    )],
                )])
            if db.execute("SELECT 1 FROM sqlite_master WHERE name = 'zones'").fetchone():
                columns = {row[1] for row in db.execute("PRAGMA table_info(zones)")}
                if "floor_id" not in columns:
                    db.execute("ALTER TABLE zones ADD COLUMN floor_id TEXT REFERENCES floors(id)")
                    db.execute("UPDATE zones SET floor_id = ?", (DEFAULT_FLOOR_ID,))
                return

            db.execute("""
                CREATE TABLE zones (
                    id TEXT PRIMARY KEY,
                    floor_id TEXT NOT NULL REFERENCES floors(id),
                    name TEXT NOT NULL,
                    x REAL NOT NULL,
                    y REAL NOT NULL,
                    width REAL NOT NULL CHECK (width > 0),
                    height REAL NOT NULL CHECK (height > 0),
                    display_order INTEGER NOT NULL
                )
            """)
            db.execute("""
                CREATE TABLE scanner_zone_bindings (
                    scanner_id TEXT PRIMARY KEY,
                    zone_id TEXT NOT NULL UNIQUE REFERENCES zones(id) ON DELETE RESTRICT
                )
            """)
            positions = {}
            if db.execute("SELECT 1 FROM sqlite_master WHERE name = 'table_positions'").fetchone():
                for zone_id, x, y in db.execute("SELECT zone_id, x, y FROM table_positions"):
                    positions[zone_id] = {"x": x, "y": y}
            self._write_zones(db, [
                zone.model_copy(update={
                    "shape": zone.shape.model_copy(update=positions.get(zone.id, {})),
                })
                for zone in zones
            ])
            db.executemany(
                "INSERT INTO scanner_zone_bindings VALUES (?, ?)",
                [(mapping.scanner_id, mapping.zone_id) for mapping in mappings],
            )

    def _connect(self):
        db = sqlite3.connect(self.path)
        db.execute("PRAGMA foreign_keys = ON")
        return db

    @staticmethod
    def _read_scanners(db):
        return [
            Scanner(id=scanner_id, name=name, position=Position(x=x, y=y), range=scanner_range)
            for scanner_id, name, x, y, scanner_range in db.execute(
                "SELECT id, name, x, y, scanner_range FROM scanners ORDER BY id"
            )
        ]

    @staticmethod
    def _write_scanners(db, scanners):
        db.executemany("""
            INSERT INTO scanners (id, name, x, y, scanner_range) VALUES (?, ?, ?, ?, ?)
            ON CONFLICT (id) DO UPDATE SET
                name = excluded.name, x = excluded.x, y = excluded.y,
                scanner_range = excluded.scanner_range
        """, [
            (scanner.id, scanner.name, scanner.position.x, scanner.position.y, scanner.range)
            for scanner in scanners
        ])

    def get_scanners(self) -> list[Scanner]:
        with closing(self._connect()) as db:
            return self._read_scanners(db)

    def _scanner_layout(self, db):
        return {
            "revision": self._revision(db),
            "scanners": self._read_scanners(db),
            "bindings": self._read_mappings(db),
            "zones": self._read_zones(db),
            "floors": self._read_floors(db),
        }

    def get_scanner_layout(self):
        with closing(self._connect()) as db, db:
            db.execute("BEGIN")
            return self._scanner_layout(db)

    def save_scanner_layout(self, update: ScannerUpdate):
        with closing(self._connect()) as db, db:
            db.execute("BEGIN IMMEDIATE")
            if update.revision != self._revision(db):
                raise LayoutConflict

            scanners = {scanner.id: scanner for scanner in update.scanners}
            if len(scanners) != len(update.scanners):
                raise ValueError("ID сканеров должны быть уникальными")
            for scanner in scanners.values():
                if not re.fullmatch(r"[A-Za-z0-9._-]{1,64}", scanner.id):
                    raise ValueError(f"Недопустимый MQTT ID: {scanner.id}")
                if not scanner.name.strip() or len(scanner.name) > 100:
                    raise ValueError(f"Введите название сканера {scanner.id} до 100 символов")
                if not all(map(math.isfinite, (scanner.position.x, scanner.position.y, scanner.range))):
                    raise ValueError(f"Для сканера {scanner.id} нужны конечные координаты и дальность")

            zone_ids = {zone.id for zone in self._read_zones(db)}
            bound_scanners = set()
            bound_zones = set()
            for binding in update.bindings:
                if binding.scanner_id not in scanners or binding.zone_id not in zone_ids:
                    raise ValueError("Сканер или стол из привязки не найден")
                if binding.scanner_id in bound_scanners or binding.zone_id in bound_zones:
                    raise ValueError("Каждый сканер и каждый стол могут участвовать только в одной привязке")
                bound_scanners.add(binding.scanner_id)
                bound_zones.add(binding.zone_id)

            removed_scanners = {scanner.id for scanner in self._read_scanners(db)} - scanners.keys()
            for binding in self._read_mappings(db):
                if binding.scanner_id in removed_scanners:
                    raise ValueError(f"Сначала отвяжите сканер {binding.scanner_id} от стола")

            self._write_scanners(db, update.scanners)
            db.execute("DELETE FROM scanner_zone_bindings")
            db.executemany(
                "INSERT INTO scanner_zone_bindings VALUES (?, ?)",
                [(binding.scanner_id, binding.zone_id) for binding in update.bindings],
            )
            db.executemany("DELETE FROM scanners WHERE id = ?", [(scanner_id,) for scanner_id in removed_scanners])
            db.execute("UPDATE layout_revision SET revision = revision + 1 WHERE id = 1")
            return self._scanner_layout(db)

    @staticmethod
    def _read_floors(db):
        return [
            Floor(id=floor_id, name=name, outline=json.loads(outline))
            for floor_id, name, outline in db.execute(
                "SELECT id, name, outline FROM floors ORDER BY display_order"
            )
        ]

    @staticmethod
    def _write_floors(db, floors):
        db.executemany("""
            INSERT INTO floors VALUES (?, ?, ?, ?)
            ON CONFLICT (id) DO UPDATE SET
                name = excluded.name, outline = excluded.outline,
                display_order = excluded.display_order
        """, [
            (floor.id, floor.name,
             json.dumps([point.model_dump() for point in floor.outline]), order)
            for order, floor in enumerate(floors)
        ])

    @staticmethod
    def _read_zones(db):
        rows = db.execute("SELECT id, floor_id, name, x, y, width, height FROM zones ORDER BY display_order")
        return [
            Zone(id=zone_id, floor_id=floor_id, name=name, shape=RectangleShape(x=x, y=y, width=width, height=height))
            for zone_id, floor_id, name, x, y, width, height in rows
        ]

    @staticmethod
    def _read_mappings(db):
        return [
            ScannerZoneMapping(scanner_id=scanner_id, zone_id=zone_id)
            for scanner_id, zone_id in db.execute(
                "SELECT scanner_id, zone_id FROM scanner_zone_bindings ORDER BY scanner_id"
            )
        ]

    @staticmethod
    def _write_zones(db, zones):
        db.executemany("""
            INSERT INTO zones (id, floor_id, name, x, y, width, height, display_order)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?)
            ON CONFLICT (id) DO UPDATE SET
                floor_id = excluded.floor_id, name = excluded.name, x = excluded.x, y = excluded.y,
                width = excluded.width, height = excluded.height,
                display_order = excluded.display_order
        """, [
            (zone.id, zone.floor_id, zone.name, zone.shape.x, zone.shape.y,
             zone.shape.width, zone.shape.height, order)
            for order, zone in enumerate(zones)
        ])

    def load(self) -> tuple[int, list[Zone], list[ScannerZoneMapping], list[Floor]]:
        with closing(self._connect()) as db, db:
            db.execute("BEGIN")
            return self._revision(db), self._read_zones(db), self._read_mappings(db), self._read_floors(db)

    def save(
        self, update: LayoutUpdate | PositionUpdate, *, width: float, height: float
    ) -> tuple[int, list[Zone], list[ScannerZoneMapping], list[Floor]]:
        with closing(self._connect()) as db, db:
            db.execute("BEGIN IMMEDIATE")
            revision = self._revision(db)
            if update.revision != revision:
                raise LayoutConflict

            current = {zone.id: zone for zone in self._read_zones(db)}
            mappings = self._read_mappings(db)
            current_floors = self._read_floors(db)
            if isinstance(update, PositionUpdate):
                unknown = update.positions.keys() - current.keys()
                if unknown:
                    raise ValueError(f"Зона {min(unknown)} не найдена")
                zones = [
                    zone.model_copy(update={
                        "shape": zone.shape.model_copy(update=update.positions[zone.id].model_dump()),
                    }) if zone.id in update.positions else zone
                    for zone in current.values()
                ]
            else:
                zones = update.zones

            floors = update.floors if isinstance(update, LayoutUpdate) and update.floors is not None else current_floors
            floors_by_id = {floor.id: floor for floor in floors}
            if len(floors_by_id) != len(floors) or any(
                floor.id not in floors_by_id for floor in current_floors
            ):
                raise ValueError("Существующие этажи должны сохраняться, а их идентификаторы должны быть уникальными")
            for floor in floors:
                if not floor.id.strip() or not floor.name.strip():
                    raise ValueError("Для каждого этажа нужны идентификатор и название")
                if not valid_outline(floor.outline, width, height):
                    raise ValueError(f"Контур этажа «{floor.name}» должен быть замкнутым, без пересечений и в границах карты")

            zones_by_id = {zone.id: zone for zone in zones}
            if len(zones_by_id) != len(zones):
                raise ValueError("Идентификаторы столов должны быть уникальными")
            for zone in zones:
                shape = zone.shape
                if not zone.id.strip() or not zone.name.strip():
                    raise ValueError("Для каждого стола нужны идентификатор и название")
                floor = floors_by_id.get(zone.floor_id)
                if floor is None:
                    raise ValueError(f"Для стола «{zone.name}» указан неизвестный этаж")
                if not (
                    0 <= shape.x <= width - shape.width
                    and 0 <= shape.y <= height - shape.height
                    and contains_table(floor.outline, shape)
                ):
                    raise ValueError(f"Стол «{zone.name}» выходит за контур этажа «{floor.name}»")

            removed = current.keys() - zones_by_id.keys()
            for mapping in mappings:
                if mapping.zone_id in removed:
                    name = current[mapping.zone_id].name
                    raise ValueError(f"К столу «{name}» привязан сканер {mapping.scanner_id}")

            self._write_floors(db, floors)
            self._write_zones(db, zones)
            db.executemany("DELETE FROM zones WHERE id = ?", [(zone_id,) for zone_id in removed])
            db.execute("UPDATE layout_revision SET revision = revision + 1 WHERE id = 1")
        return revision + 1, zones, mappings, floors

    @staticmethod
    def _revision(db: sqlite3.Connection) -> int:
        return db.execute("SELECT revision FROM layout_revision WHERE id = 1").fetchone()[0]
