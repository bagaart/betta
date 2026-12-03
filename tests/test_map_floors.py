import sqlite3
from contextlib import closing

import pytest

from backend.models import Floor, RoomPoint
from backend.storage.map_layout import LayoutUpdate, MapLayout


def test_migrate_single_floor_and_save_second_floor(tmp_path):
    path = tmp_path / "layout.sqlite3"
    with closing(sqlite3.connect(path)) as db, db:
        db.executescript("""
            CREATE TABLE layout_revision (id INTEGER PRIMARY KEY, revision INTEGER);
            INSERT INTO layout_revision VALUES (1, 4);
            CREATE TABLE zones (
                id TEXT PRIMARY KEY, name TEXT, x REAL, y REAL,
                width REAL, height REAL, display_order INTEGER
            );
            INSERT INTO zones VALUES ('zone-1', 'Saved', 2, 1, 3, 2, 0);
            CREATE TABLE scanner_zone_bindings (
                scanner_id TEXT PRIMARY KEY,
                zone_id TEXT NOT NULL UNIQUE REFERENCES zones(id) ON DELETE RESTRICT
            );
            INSERT INTO scanner_zone_bindings VALUES ('scanner-1', 'zone-1');
        """)

    layout = MapLayout(path, [], [])
    revision, zones, mappings, floors = layout.load()
    assert revision == 4
    assert (zones[0].floor_id, zones[0].shape.x, zones[0].name) == ("floor-1", 2, "Saved")
    assert mappings[0].zone_id == zones[0].id

    upper = Floor(id="upper", name="Upper", outline=[
        RoomPoint(x=x, y=y) for x, y in ((0, 0), (20, 0), (20, 4), (5, 4), (5, 10), (0, 10))
    ])
    table = zones[0].model_copy(update={"id": "upper-table", "floor_id": upper.id})
    request = LayoutUpdate(revision=revision, zones=[*zones, table], floors=[*floors, upper])
    assert layout.save(request, width=20, height=10)[0] == 5
    assert MapLayout(path, [], []).load() == (5, [*zones, table], mappings, [*floors, upper])


def test_reject_self_intersection_and_table_crossing_concave_outline(tmp_path):
    layout = MapLayout(tmp_path / "layout.sqlite3", [], [])
    revision, _, _, floors = layout.load()
    floor = floors[0]
    floor.outline = [RoomPoint(x=x, y=y) for x, y in ((0, 0), (20, 10), (0, 10), (20, 0))]
    with pytest.raises(ValueError):
        layout.save(LayoutUpdate(revision=revision, zones=[], floors=floors), width=20, height=10)

    floor.outline = [RoomPoint(x=x, y=y) for x, y in (
        (0, 0), (20, 0), (20, 10), (12, 10), (12, 4), (8, 4), (8, 10), (0, 10)
    )]
    # All four corners fit, but the table crosses the notch in the room.
    update = LayoutUpdate(revision=revision, floors=floors, zones=[{
        "id": "table", "name": "Crossing", "shape": {"x": 6, "y": 5, "width": 8, "height": 2}
    }])
    with pytest.raises(ValueError, match="Crossing"):
        layout.save(update, width=20, height=10)
    assert layout.load()[0] == revision
