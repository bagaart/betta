import sqlite3
from contextlib import closing
from pathlib import Path

from pydantic import BaseModel, Field, FiniteFloat

from backend.models import Zone


class TablePosition(BaseModel):
    x: FiniteFloat
    y: FiniteFloat


class LayoutUpdate(BaseModel):
    revision: int = Field(ge=0)
    positions: dict[str, TablePosition]


class LayoutConflict(Exception):
    pass


class MapLayout:
    def __init__(self, path: Path):
        self.path = path
        with closing(sqlite3.connect(path)) as db, db:
            db.execute("""
                CREATE TABLE IF NOT EXISTS layout_revision (
                    id INTEGER PRIMARY KEY CHECK (id = 1),
                    revision INTEGER NOT NULL
                )
            """)
            db.execute("INSERT OR IGNORE INTO layout_revision VALUES (1, 0)")
            db.execute("""
                CREATE TABLE IF NOT EXISTS table_positions (
                    zone_id TEXT PRIMARY KEY,
                    x REAL NOT NULL,
                    y REAL NOT NULL
                )
            """)

    def load(self, zones: list[Zone]) -> tuple[int, list[Zone]]:
        with closing(sqlite3.connect(self.path)) as db, db:
            db.execute("BEGIN")
            revision = self._revision(db)
            rows = db.execute("SELECT zone_id, x, y FROM table_positions")
            positions = {zone_id: {"x": x, "y": y} for zone_id, x, y in rows}

        updated = []
        for zone in zones:
            shape = zone.shape.model_copy(update=positions.get(zone.id, {}))
            updated.append(zone.model_copy(update={"shape": shape}))
        return revision, updated

    def save(self, update: LayoutUpdate) -> int:
        with closing(sqlite3.connect(self.path)) as db, db:
            db.execute("BEGIN IMMEDIATE")
            revision = self._revision(db)
            if update.revision != revision:
                raise LayoutConflict
            db.executemany(
                """
                INSERT INTO table_positions (zone_id, x, y) VALUES (?, ?, ?)
                ON CONFLICT (zone_id) DO UPDATE SET x = excluded.x, y = excluded.y
                """,
                [(zone_id, point.x, point.y) for zone_id, point in update.positions.items()],
            )
            db.execute("UPDATE layout_revision SET revision = revision + 1 WHERE id = 1")
        return revision + 1

    @staticmethod
    def _revision(db: sqlite3.Connection) -> int:
        return db.execute("SELECT revision FROM layout_revision WHERE id = 1").fetchone()[0]
