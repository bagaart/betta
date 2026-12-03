import time
from collections import defaultdict, deque
from dataclasses import dataclass
from typing import Callable

@dataclass
class Measurement:
    scanner_id: str
    rssi: float
    timestamp: float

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

        self._measurements: dict[str, deque[Measurement]] = defaultdict(deque)

    def add(
        self,
        tag_id: str,
        scanner_id: str,
        rssi: float,
        timestamp: float | None = None,
    ) -> None:
        if not tag_id:
            raise ValueError("tag_id cannot be empty")

        if not scanner_id:
            raise ValueError("scanner_id cannot be empty")

        measurement_time = self.clock() if timestamp is None else timestamp

        measurement = Measurement(
            scanner_id=scanner_id,
            rssi=rssi,
            timestamp=measurement_time,
        )

        measurements = self._measurements[tag_id]
        measurements.append(measurement)

        self._cleanup(tag_id)

        while len(measurements) > self.max_measurements:
            measurements.popleft()

    def get(self, tag_id: str) -> list[Measurement]:
        self._cleanup(tag_id)
        return list(self._measurements.get(tag_id, []))

    def clear(self, tag_id: str) -> None:
        self._measurements.pop(tag_id, None)

    def clear_all(self) -> None:
        self._measurements.clear()

    def _cleanup(self, tag_id: str) -> None:
        measurements = self._measurements.get(tag_id)

        if not measurements:
            return

        current_time = self.clock()
        cutoff = current_time - self.window_seconds

        while measurements and measurements[0].timestamp < cutoff:
            measurements.popleft()

        if not measurements:
            self._measurements.pop(tag_id, None)