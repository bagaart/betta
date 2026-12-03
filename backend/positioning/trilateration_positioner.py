
import time
from collections.abc import Sequence

from backend.models import DetectionPacket, Scanner, TagPosition
from backend.positioning.measurement_buffer import MeasurementBuffer
from backend.positioning.rssi_distance import RSSIDistanceEstimator
from backend.positioning.trilateration_solver import Anchor, TrilaterationSolver

class TrilaterationPositioner:
    def __init__(
        self,
        scanners: Sequence[Scanner],
        measurement_buffer: MeasurementBuffer,
        distance_estimator: RSSIDistanceEstimator | None = None,
        solver: TrilaterationSolver | None = None,
    ):
        self.scanners = {scanner.id: scanner for scanner in scanners}
        self.measurement_buffer = measurement_buffer
        self.distance_estimator = (distance_estimator or RSSIDistanceEstimator())
        self.solver = (solver or TrilaterationSolver())

    def process_detection(self, packet: DetectionPacket) -> TagPosition:
        if "rssi" not in packet.measurements:
            raise ValueError("Detection packet does not contain RSSI")

        if packet.scanner_id not in self.scanners:
            raise ValueError(f"Unknown scanner: {packet.scanner_id}")

        self.measurement_buffer.add(
            tag_id=packet.tag_id,
            scanner_id=packet.scanner_id,
            rssi=packet.measurements["rssi"],
        )

        measurements = self.measurement_buffer.get(packet.tag_id)

        latest_by_scanner = {}

        for measurement in measurements:
            previous = latest_by_scanner.get(measurement.scanner_id)

            if (
                    previous is None
                    or measurement.timestamp > previous.timestamp
            ):
                latest_by_scanner[measurement.scanner_id] = measurement

        anchors = []

        for scanner_id, measurement in latest_by_scanner.items():
            scanner = self.scanners.get(scanner_id)

            if scanner is None:
                continue

            distance = self.distance_estimator.estimate(
                measurement.rssi
            )

            anchors.append(
                Anchor(
                    x=scanner.position.x,
                    y=scanner.position.y,
                    distance=distance,
                )
            )

        last_seen = (
            packet.timestamp
            if packet.timestamp is not None
            else time.time()
        )

        if len(anchors) < self.solver.min_scanners:
            return TagPosition(
                tag_id=packet.tag_id,
                mode="coordinates",
                zone_id=None,
                zone_name=None,
                x=None,
                y=None,
                last_seen=last_seen,
                status="active",
            )

        x, y = self.solver.solve(anchors)

        last_seen = (
            packet.timestamp
            if packet.timestamp is not None
            else time.time()
        )

        return TagPosition(
            tag_id=packet.tag_id,
            mode="coordinates",
            zone_id=None,
            zone_name=None,
            x=x,
            y=y,
            last_seen=last_seen,
            status="active",
        )