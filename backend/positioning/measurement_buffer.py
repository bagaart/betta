import math
import time

from collections import defaultdict, deque
from collections.abc import Callable
from dataclasses import dataclass


@dataclass
class Measurement:
    scanner_id: str
    rssi: float
    timestamp: float
    filtered_rssi: float | None = None

class MeasurementBuffer:
    def __init__(
        self,
        window_seconds: float = 2.0,
        max_measurements: int = 100,
        clock: Callable[[], float] = time.time,
    ):
        if window_seconds <= 0:
            raise ValueError("window_seconds must be greater than zero")

        if max_measurements <= 0:
            raise ValueError("max_measurements must be greater than zero")

        self.window_seconds = window_seconds
        self.max_measurements = max_measurements
        self.clock = clock

        self._measurements = defaultdict(
            lambda: defaultdict(deque)
        )

    def add(
            self,
            tag_id: str,
            scanner_id: str,
            rssi: float,
            timestamp: float | None = None,
            filtered_rssi: float | None = None,
    ) -> None:
        if not tag_id:
            raise ValueError("tag_id cannot be empty")

        if not scanner_id:
            raise ValueError("scanner_id cannot be empty")

        if isinstance(rssi, bool) or not math.isfinite(rssi):
            raise ValueError("RSSI must be finite")

        if filtered_rssi is not None:
            if (
                    isinstance(filtered_rssi, bool)
                    or not math.isfinite(filtered_rssi)
            ):
                raise ValueError("Filtered RSSI must be finite")

        measurement_time = self.clock() if timestamp is None else timestamp

        if (
                isinstance(measurement_time, bool)
                or not math.isfinite(measurement_time)
        ):
            raise ValueError("Timestamp must be finite")

        measurement = Measurement(
            scanner_id=scanner_id,
            rssi=float(rssi),
            timestamp=float(measurement_time),
            filtered_rssi=(
                float(filtered_rssi)
                if filtered_rssi is not None
                else None
            ),
        )

        # Получаем очередь конкретного сканера конкретного тега
        measurements = self._measurements[tag_id][scanner_id]

        if (
                not measurements
                or measurement.timestamp >= measurements[-1].timestamp
        ):
            measurements.append(measurement)
        else:
            items = list(measurements)
            items.append(measurement)
            items.sort(key=lambda item: item.timestamp)

            measurements.clear()
            measurements.extend(items)

        # Ограничиваем количество измерений для каждого сканера
        while len(measurements) > self.max_measurements:
            measurements.popleft()

        self._cleanup(tag_id)

    def get(self, tag_id: str) -> list[Measurement]:
        self._cleanup(tag_id)

        scanners = self._measurements.get(tag_id, {})

        result = [
            measurement
            for measurements in scanners.values()
            for measurement in measurements
        ]

        return sorted(
            result,
            key=lambda measurement: measurement.timestamp,
        )

    def clear(self, tag_id: str) -> None:
        self._measurements.pop(tag_id, None)

    def clear_all(self) -> None:
        self._measurements.clear()

    def _cleanup(self, tag_id: str) -> None:
        scanners = self._measurements.get(tag_id)

        if not scanners:
            return

        cutoff = self.clock() - self.window_seconds

        for scanner_id, measurements in list(scanners.items()):
            while (
                measurements
                and measurements[0].timestamp < cutoff
            ):
                measurements.popleft()

            if not measurements:
                del scanners[scanner_id]

        if not scanners:
            self._measurements.pop(tag_id, None)

    def get_statistics(
            self,
            tag_id: str,
            scanner_id: str,
    ) -> dict[str, float] | None:
        self._cleanup(tag_id)

        scanners = self._measurements.get(tag_id)
        if not scanners:
            return None

        measurements = scanners.get(scanner_id)
        if not measurements or len(measurements) < 2:
            return None

        raw_values = [
            measurement.rssi
            for measurement in measurements
        ]

        filtered_values = [
            measurement.filtered_rssi
            for measurement in measurements
            if measurement.filtered_rssi is not None
        ]

        def calculate(values: list[float]) -> tuple[float, float]:
            mean = sum(values) / len(values)
            variance = sum((value - mean) ** 2 for value in values) / len(values)
            return mean, variance

        raw_mean, raw_variance = calculate(raw_values)

        if filtered_values:
            filtered_mean, filtered_variance = calculate(filtered_values)
        else:
            filtered_mean = raw_mean
            filtered_variance = raw_variance

        return {
            "count": float(len(raw_values)),
            "raw_mean": raw_mean,
            "raw_variance": raw_variance,
            "filtered_mean": filtered_mean,
            "filtered_variance": filtered_variance,
        }