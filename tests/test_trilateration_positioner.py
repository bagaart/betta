import pytest
import math
from backend.models import DetectionPacket, Scanner, Position
from backend.positioning.measurement_buffer import MeasurementBuffer
from backend.positioning.trilateration_positioner import (
    TrilaterationPositioner,
)

def create_scanners():
    return [
        Scanner(
            id="scanner-1",
            name="Scanner 1",
            position=Position(x=0.0, y=0.0),
            range=20.0,
        ),
        Scanner(
            id="scanner-2",
            name="Scanner 2",
            position=Position(x=10.0, y=0.0),
            range=20.0,
        ),
        Scanner(
            id="scanner-3",
            name="Scanner 3",
            position=Position(x=0.0, y=10.0),
            range=20.0,
        ),
    ]


def create_packet(scanner_id, rssi=-59.0):
    return DetectionPacket(
        tag_id="tag-1",
        scanner_id=scanner_id,
        measurements={"rssi": rssi},
    )



def test_positioner_returns_coordinates():
    positioner = TrilaterationPositioner(
        scanners=create_scanners(),
        measurement_buffer=MeasurementBuffer(),
    )

    distance_1 = 5.0
    distance_2 = math.sqrt(65)
    distance_3 = math.sqrt(45)

    rssi_1 = -59 - 20 * math.log10(distance_1)
    rssi_2 = -59 - 20 * math.log10(distance_2)
    rssi_3 = -59 - 20 * math.log10(distance_3)

    positioner.process_detection(
        create_packet("scanner-1", rssi_1)
    )

    positioner.process_detection(
        create_packet("scanner-2", rssi_2)
    )

    result = positioner.process_detection(
        create_packet("scanner-3", rssi_3)
    )

    assert result.mode == "coordinates"
    assert result.tag_id == "tag-1"
    assert result.x == pytest.approx(3.0)
    assert result.y == pytest.approx(4.0)
    assert result.status == "active"

def test_unknown_scanner_is_rejected():
    positioner = TrilaterationPositioner(
        scanners=create_scanners(),
        measurement_buffer=MeasurementBuffer(),
    )

    with pytest.raises(ValueError, match="Unknown scanner"):
        positioner.process_detection(
            create_packet("unknown-scanner")
        )


def test_packet_without_rssi_is_rejected():
    positioner = TrilaterationPositioner(
        scanners=create_scanners(),
        measurement_buffer=MeasurementBuffer(),
    )

    packet = DetectionPacket(
        tag_id="tag-1",
        scanner_id="scanner-1",
        measurements={},
    )

    with pytest.raises(ValueError, match="RSSI"):
        positioner.process_detection(packet)


def test_not_enough_scanners():
    positioner = TrilaterationPositioner(
        scanners=create_scanners(),
        measurement_buffer=MeasurementBuffer(),
    )

    positioner.process_detection(create_packet("scanner-1"))
    positioner.process_detection(create_packet("scanner-1"))
    result = positioner.process_detection(create_packet("scanner-1"))

    assert result.mode == "coordinates"
    assert result.x is None
    assert result.y is None
    assert result.status == "active"
