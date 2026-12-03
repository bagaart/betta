from contextlib import closing
from pathlib import Path

import pytest

from backend.models import Position, RectangleShape, Scanner, ScannerZoneMapping, Zone
from backend.storage.map_layout import LayoutConflict, LayoutUpdate, MapLayout, ScannerUpdate


def test_scanner_registry_migration_and_rebinding(tmp_path: Path):
    path = tmp_path / "layout.sqlite3"
    scanner = Scanner(id="scanner-1", name="Scanner 1", position=Position(x=1, y=2), range=10)
    zones = [
        Zone(id=key, name=key, shape=RectangleShape(x=1, y=1, width=3, height=2))
        for key in ("table-a", "table-b")
    ]
    first_binding = ScannerZoneMapping(scanner_id=scanner.id, zone_id=zones[0].id)
    layout = MapLayout(path, zones, [first_binding], scanners=[scanner])
    # Simulate the layout DB before scanner registration was added.
    with closing(layout._connect()) as db, db:
        db.execute("DROP TABLE scanners")
    layout = MapLayout(path, zones, [first_binding], scanners=[scanner])
    before = layout.get_scanner_layout()
    assert before["scanners"] == [scanner]
    assert before["bindings"] == [first_binding]

    new = scanner.model_copy(update={"id": "scanner-2", "name": "Scanner 2"})
    changed_binding = first_binding.model_copy(update={"zone_id": zones[1].id})
    duplicate = changed_binding.model_copy(update={"scanner_id": new.id})
    with pytest.raises(ValueError):
        layout.save_scanner_layout(ScannerUpdate(
            revision=before["revision"], scanners=[scanner, new], bindings=[changed_binding, duplicate],
        ))
    assert layout.get_scanner_layout() == before

    after = layout.save_scanner_layout(ScannerUpdate(
        revision=before["revision"], scanners=[scanner, new], bindings=[changed_binding],
    ))
    with pytest.raises(LayoutConflict):
        layout.save(LayoutUpdate(revision=before["revision"], zones=zones), width=20, height=10)
    with pytest.raises(ValueError, match="scanner-1"):
        layout.save_scanner_layout(ScannerUpdate(revision=after["revision"], scanners=[new], bindings=[]))
    assert MapLayout(path, zones, [first_binding], scanners=[scanner]).get_scanner_layout() == after

    unbound = layout.save_scanner_layout(ScannerUpdate(
        revision=after["revision"], scanners=[scanner, new], bindings=[],
    ))
    layout.save_scanner_layout(ScannerUpdate(revision=unbound["revision"], scanners=[], bindings=[]))
    assert MapLayout(path, zones, [first_binding], scanners=[scanner]).get_scanners() == []
