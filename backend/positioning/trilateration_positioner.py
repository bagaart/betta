import time
import math
import logging

logger = logging.getLogger(__name__)

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s | %(levelname)s | %(name)s | %(message)s",
    force=True,
)

from collections.abc import Sequence

from backend.models import DetectionPacket, Scanner, TagPosition
from backend.positioning.base import BasePositioner
from backend.positioning.measurement_buffer import MeasurementBuffer
from backend.positioning.rssi_distance import RSSIDistanceEstimator
from backend.positioning.rssi_filter import RSSIFilter
from backend.positioning.trilateration_solver import (
    Anchor,
    TrilaterationSolver,
)

class TrilaterationPositioner(BasePositioner):
    def __init__(
        self,
        scanners: Sequence[Scanner],
        measurement_buffer: MeasurementBuffer,
        distance_estimator: RSSIDistanceEstimator | None = None,
        solver: TrilaterationSolver | None = None,
        rssi_filter: RSSIFilter | None = None,
    ):
        self.scanners = {scanner.id: scanner for scanner in scanners}
        self.measurement_buffer = measurement_buffer
        self.distance_estimator = (distance_estimator or RSSIDistanceEstimator())
        self.solver = (solver or TrilaterationSolver())
        self.rssi_filter = rssi_filter or RSSIFilter()

    def process_detection(self, packet: DetectionPacket) -> TagPosition:
        if "rssi" not in packet.measurements:
            raise ValueError("Detection packet does not contain RSSI")

        if packet.scanner_id not in self.scanners:
            raise ValueError(f"Unknown scanner: {packet.scanner_id}")

        rssi = packet.measurements["rssi"]

        timestamp = (
            packet.timestamp
            if packet.timestamp is not None
            else time.time()
        )

        if not math.isfinite(timestamp):
            raise ValueError("Invalid packet timestamp")

        filtered_rssi = self.rssi_filter.update(
            tag_id=packet.tag_id,
            scanner_id=packet.scanner_id,
            rssi=float(rssi),
            timestamp=timestamp,
        )

        self.measurement_buffer.add(
            tag_id=packet.tag_id,
            scanner_id=packet.scanner_id,
            rssi=float(rssi),
            timestamp=timestamp,
            filtered_rssi=filtered_rssi,
        )

        measurements = self.measurement_buffer.get(packet.tag_id)

        latest_by_scanner = {}

        for measurement in measurements:
            previous = latest_by_scanner.get(
                measurement.scanner_id
            )

            if (
                    previous is None
                    or measurement.timestamp > previous.timestamp
            ):
                latest_by_scanner[
                    measurement.scanner_id
                ] = measurement

        anchors = []

        for scanner_id, measurement in latest_by_scanner.items():
            scanner = self.scanners.get(scanner_id)

            if scanner is None:
                continue

            signal = (
                measurement.filtered_rssi
                if measurement.filtered_rssi is not None
                else measurement.rssi
            )

            distance = self.distance_estimator.estimate(signal)

            stats = self.measurement_buffer.get_statistics(
                tag_id=packet.tag_id,
                scanner_id=scanner_id,
            )

            if stats is not None and stats["count"] >= 3:
                distance_variance = self.distance_estimator.estimate_variance(
                    distance=distance,
                    rssi_variance=stats["raw_variance"],
                )
                weight = self._calculate_weight(distance_variance)
            else:
                distance_variance = None
                weight = 1.0

            logger.info(
                "Distance quality: tag=%s scanner=%s distance=%.2f variance=%s weight=%.4f",
                packet.tag_id,
                scanner_id,
                distance,
                distance_variance,
                weight,
            )

            anchors.append(
                Anchor(
                    x=scanner.position.x,
                    y=scanner.position.y,
                    distance=distance,
                    weight=1.0,
                )
            )

        last_seen = timestamp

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

    def _calculate_weight(self, variance: float) -> float:
        epsilon = 1e-6
        return 1.0 / (variance + epsilon)
