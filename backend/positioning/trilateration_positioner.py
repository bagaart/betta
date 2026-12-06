
import time
import math
import logging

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
from backend.positioning.coordinate_filter import CoordinateFilter

logger = logging.getLogger(__name__)


class TrilaterationPositioner(BasePositioner):

    def __init__(
        self,
        scanners: Sequence[Scanner],
        measurement_buffer: MeasurementBuffer,
        distance_estimator: RSSIDistanceEstimator | None = None,
        solver: TrilaterationSolver | None = None,
        rssi_filter: RSSIFilter | None = None,
    ):
        self.scanners = {
            scanner.id: scanner for scanner in scanners
        }

        self.measurement_buffer = measurement_buffer

        self.distance_estimator = (
                distance_estimator or RSSIDistanceEstimator()
        )

        self.distance_estimator.log_configuration(logger)

        self.solver = solver or TrilaterationSolver()
        self.rssi_filter = rssi_filter or RSSIFilter()
        self.coordinate_filter = CoordinateFilter()

        logger.info("=" * 70)
        logger.info("TRILATERATION POSITIONER INITIALIZED")
        logger.info("Registered scanners: %d", len(self.scanners))
        logger.info("Required scanners: %d", self.solver.min_scanners)

        for scanner_id, scanner in self.scanners.items():
            logger.info(
                "Scanner: id=%s position=(%.3f, %.3f)",
                scanner_id,
                scanner.position.x,
                scanner.position.y,
            )

        logger.info("=" * 70)

    def process_detection(
        self,
        packet: DetectionPacket,
    ) -> TagPosition:

        logger.info("-" * 70)

        logger.info(
            "DETECTION RECEIVED: tag=%s scanner=%s timestamp=%s",
            packet.tag_id,
            packet.scanner_id,
            packet.timestamp,
        )

        # ----------------------------------------------------
        # 1. ПРОВЕРКА ПАКЕТА
        # ----------------------------------------------------

        if "rssi" not in packet.measurements:
            logger.error(
                "PACKET REJECTED: RSSI is missing. measurements=%s",
                packet.measurements,
            )
            raise ValueError(
                "Detection packet does not contain RSSI"
            )

        if packet.scanner_id not in self.scanners:
            logger.error(
                "UNKNOWN SCANNER: %s. Registered scanners: %s",
                packet.scanner_id,
                list(self.scanners.keys()),
            )

            raise ValueError(
                f"Unknown scanner: {packet.scanner_id}"
            )

        rssi = packet.measurements["rssi"]

        if not math.isfinite(float(rssi)) or float(rssi) > 0:
            logger.error(
                "INVALID RSSI: tag=%s scanner=%s rssi=%s",
                packet.tag_id,
                packet.scanner_id,
                rssi,
            )
            raise ValueError("Invalid RSSI")

        logger.info(
            "RAW RSSI: tag=%s scanner=%s rssi=%.2f dBm",
            packet.tag_id,
            packet.scanner_id,
            float(rssi),
        )

        # ----------------------------------------------------
        # 2. ВРЕМЯ ПОЛУЧЕНИЯ ИЗМЕРЕНИЯ
        # ----------------------------------------------------

        # Используем единое время сервера для фильтра и буфера.
        # timestamp от ESP32 пока не используем: это millis()/1000.

        received_at = time.time()

        logger.info(
            "SERVER TIMESTAMP: %.3f | ESP32 TIMESTAMP: %s",
            received_at,
            packet.timestamp,
        )

        # ----------------------------------------------------
        # 3. ФИЛЬТРАЦИЯ RSSI
        # ----------------------------------------------------

        filtered_rssi = self.rssi_filter.update(
            tag_id=packet.tag_id,
            scanner_id=packet.scanner_id,
            rssi=float(rssi),
            timestamp=received_at,
        )

        logger.info(
            "RSSI FILTER: tag=%s scanner=%s raw=%.2f filtered=%.2f",
            packet.tag_id,
            packet.scanner_id,
            float(rssi),
            filtered_rssi,
        )

        # ----------------------------------------------------
        # 4. СОХРАНЕНИЕ ИЗМЕРЕНИЯ
        # ----------------------------------------------------

        self.measurement_buffer.add(
            tag_id=packet.tag_id,
            scanner_id=packet.scanner_id,
            rssi=float(rssi),
            timestamp=received_at,
            filtered_rssi=filtered_rssi,
        )

        measurements = self.measurement_buffer.get(
            packet.tag_id
        )

        logger.info(
            "BUFFER: tag=%s total_measurements=%d",
            packet.tag_id,
            len(measurements),
        )

        # ----------------------------------------------------
        # 5. ПОСЛЕДНЕЕ ИЗМЕРЕНИЕ ОТ КАЖДОГО СКАНЕРА
        # ----------------------------------------------------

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

        logger.info(
            "ACTIVE SCANNERS: %d / %d required",
            len(latest_by_scanner),
            self.solver.min_scanners,
        )

        for scanner_id, measurement in latest_by_scanner.items():

            logger.info(
                "BUFFER ENTRY: scanner=%s raw_rssi=%.2f filtered_rssi=%s timestamp=%.3f",
                scanner_id,
                measurement.rssi,
                measurement.filtered_rssi,
                measurement.timestamp,
            )

        # ----------------------------------------------------
        # 6. РАСЧЁТ РАССТОЯНИЙ
        # ----------------------------------------------------

        anchors = []

        for scanner_id, measurement in latest_by_scanner.items():

            scanner = self.scanners.get(scanner_id)

            if scanner is None:
                logger.warning(
                    "SCANNER SKIPPED: %s not registered",
                    scanner_id,
                )
                continue

            signal = (
                measurement.filtered_rssi
                if measurement.filtered_rssi is not None
                else measurement.rssi
            )

            distance = self.distance_estimator.estimate(
                rssi=signal,
                scanner_id=scanner_id,
            )

            logger.info(
                "DISTANCE ESTIMATED: tag=%s scanner=%s "
                "rssi=%.2f distance=%.3f m "
                "scanner_position=(%.3f, %.3f)",
                packet.tag_id,
                scanner_id,
                signal,
                distance,
                scanner.position.x,
                scanner.position.y,
            )

            # ------------------------------------------------
            # 7. СТАТИСТИКА И ВЕС
            # ------------------------------------------------

            stats = self.measurement_buffer.get_statistics(
                tag_id=packet.tag_id,
                scanner_id=scanner_id,
            )

            if stats is not None:

                logger.info(
                    "RSSI STATISTICS: scanner=%s count=%s raw_variance=%s",
                    scanner_id,
                    stats.get("count"),
                    stats.get("raw_variance"),
                )

            if stats is not None and stats["count"] >= 3:

                distance_variance = (
                    self.distance_estimator.estimate_variance(
                        distance=distance,
                        rssi_variance=stats["filtered_variance"],
                        scanner_id=scanner_id,
                    )
                )

                weight = self._calculate_weight(
                    distance_variance
                )

            else:
                distance_variance = None
                weight = 1.0

            logger.info(
                "DISTANCE QUALITY: scanner=%s "
                "variance=%s weight=%.6f",
                scanner_id,
                distance_variance,
                weight,
            )

            # ВАЖНО: теперь передаём рассчитанный вес,
            # а не фиксированное значение 1.0.

            anchors.append(
                Anchor(
                    x=scanner.position.x,
                    y=scanner.position.y,
                    distance=distance,
                    weight=weight,
                )
            )

        # ----------------------------------------------------
        # 8. ПРОВЕРКА КОЛИЧЕСТВА ЯКОРЕЙ
        # ----------------------------------------------------

        logger.info(
            "TRILATERATION INPUT: tag=%s anchors=%d required=%d",
            packet.tag_id,
            len(anchors),
            self.solver.min_scanners,
        )

        if len(anchors) < self.solver.min_scanners:

            logger.warning(
                "NOT ENOUGH SCANNERS: tag=%s available=%d required=%d",
                packet.tag_id,
                len(anchors),
                self.solver.min_scanners,
            )

            logger.warning(
                "COORDINATES NOT CALCULATED"
            )

            return TagPosition(
                tag_id=packet.tag_id,
                mode="coordinates",
                zone_id=None,
                zone_name=None,
                x=None,
                y=None,
                last_seen=received_at,
                status="active",
            )

        # ----------------------------------------------------
        # 9. РАСЧЁТ ТРИАНГУЛЯЦИИ
        # ----------------------------------------------------

        logger.info(
            "STARTING TRILATERATION: tag=%s",
            packet.tag_id,
        )

        for index, anchor in enumerate(anchors):

            logger.info(
                "ANCHOR %d: x=%.3f y=%.3f distance=%.3f weight=%.6f",
                index + 1,
                anchor.x,
                anchor.y,
                anchor.distance,
                anchor.weight,
            )

        try:

            x, y = self.solver.solve(anchors)

            raw_x, raw_y = x, y

            x, y = self.coordinate_filter.update(
                tag_id=packet.tag_id,
                x=x,
                y=y,
            )
            logger.info(
                "   raw_x=%.3f raw_y=%.3f  x=%.3f y=%.3f",
                raw_x,
                raw_y,
                x,
                y
            )

        except Exception:

            logger.exception(
                "TRILATERATION SOLVER FAILED: tag=%s anchors=%d",
                packet.tag_id,
                len(anchors),
            )

            raise

        # ----------------------------------------------------
        # 10. ПРОВЕРКА РЕЗУЛЬТАТА
        # ----------------------------------------------------

        if (
            x is None
            or y is None
            or not math.isfinite(x)
            or not math.isfinite(y)
        ):

            logger.error(
                "INVALID COORDINATES: tag=%s x=%s y=%s",
                packet.tag_id,
                x,
                y,
            )

            return TagPosition(
                tag_id=packet.tag_id,
                mode="coordinates",
                zone_id=None,
                zone_name=None,
                x=None,
                y=None,
                last_seen=received_at,
                status="active",
            )

        logger.info(
            "POSITION CALCULATED SUCCESSFULLY: "
            "tag=%s X=%.3f Y=%.3f",
            packet.tag_id,
            x,
            y,
        )

        logger.info("-" * 70)

        return TagPosition(
            tag_id=packet.tag_id,
            mode="coordinates",
            zone_id=None,
            zone_name=None,
            x=x,
            y=y,
            last_seen=received_at,
            status="active",
        )

    def _calculate_weight(self, variance: float) -> float:
        min_variance = 0.1
        max_weight = 5.0

        safe_variance = max(variance, min_variance)
        return min(1.0 / safe_variance, max_weight)
