import pytest

from backend.models import (
    DetectionPacket,
    Zone,
    RectangleShape,
    ScannerZoneMapping,
)
from backend.positioning.zone_positioner import ZonePositioner
from backend.positioning.positioning_manager import PositioningManager


@pytest.fixture
def manager():
    zones = [
        Zone(
            id="zone-1",
            name="Стол №1",
            shape=RectangleShape(
                type="rectangle",
                x=1,
                y=1,
                width=4,
                height=3,
            ),
        )
    ]

    mappings = [
        ScannerZoneMapping(
            scanner_id="scanner-1",
            zone_id="zone-1",
        )
    ]

    zone_positioner = ZonePositioner(zones, mappings)

    return PositioningManager(
        positioners={"zone": zone_positioner},
        initial_mode="zone",
    )


def test_initial_mode_is_zone(manager):
    assert manager.mode == "zone"


def test_zone_positioning_works(manager):
    packet = DetectionPacket(
        tag_id="tag-001",
        scanner_id="scanner-1",
        measurements={"rssi": -65},
    )

    position = manager.process_detection(packet)

    assert position.tag_id == "tag-001"
    assert position.mode == "zone"
    assert position.zone_id == "zone-1"


def test_unknown_mode_is_rejected(manager):
    with pytest.raises(ValueError):
        manager.set_mode("unknown")


def test_register_new_positioner():
    zone_positioner = ZonePositioner([], [])

    manager = PositioningManager(
        positioners={"zone": zone_positioner}
    )

    manager.register_positioner(
        "test",
        zone_positioner,
    )

    manager.set_mode("test")

    assert manager.mode == "test"
