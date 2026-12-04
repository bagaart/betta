import math
import statistics

from collections import defaultdict, deque
from dataclasses import dataclass

@dataclass
class FilterState:
    samples: deque
    ema: float | None = None
    last_timestamp: float | None = None

class RSSIFilter:
    def __init__(
        self,
        window_size: int = 5,
        alpha: float = 0.3,
        outlier_threshold_db: float = 8.0,
        mad_multiplier: float = 3.0,
    ):
        if window_size < 1:
            raise ValueError("window_size must be positive")

        if not 0 < alpha <= 1:
            raise ValueError("alpha must be between 0 and 1")

        if outlier_threshold_db <= 0:
            raise ValueError("outlier_threshold_db must be positive")

        if mad_multiplier <= 0:
            raise ValueError("mad_multiplier must be positive")

        self.window_size = window_size
        self.alpha = alpha
        self.outlier_threshold_db = outlier_threshold_db
        self.mad_multiplier = mad_multiplier

        self._states: dict[
            tuple[str, str], FilterState
        ] = {}

    def update(
            self,
            tag_id: str,
            scanner_id: str,
            rssi: float,
            timestamp: float,
    ) -> float:

        if not math.isfinite(rssi) or rssi > 0:
            raise ValueError("Invalid RSSI")

        if not math.isfinite(timestamp):
            raise ValueError("Invalid timestamp")

        key = (tag_id, scanner_id)

        state = self._states.get(key)

        if state is None:
            state = FilterState(
                samples=deque(maxlen=self.window_size)
            )
            self._states[key] = state

        if (
                state.last_timestamp is not None
                and timestamp < state.last_timestamp
        ):
            return state.ema

        state.last_timestamp = timestamp

        if state.ema is None:
            state.samples.append(rssi)
            state.ema = rssi
            return rssi

        if len(state.samples) >= 3:
            median = statistics.median(state.samples)

            deviations = [
                abs(value - median)
                for value in state.samples
            ]

            mad = statistics.median(deviations)

            threshold = max(
                self.outlier_threshold_db,
                self.mad_multiplier * 1.4826 * mad,
            )

            if abs(rssi - median) > threshold:
                return state.ema

        state.samples.append(rssi)

        filtered = statistics.median(state.samples)

        state.ema = (
                self.alpha * filtered
                + (1.0 - self.alpha) * state.ema
        )

        return state.ema

    def get(
            self,
            tag_id: str,
            scanner_id: str,
    ) -> float | None:

        state = self._states.get((tag_id, scanner_id))

        return state.ema if state is not None else None

    def reset(
            self,
            tag_id: str,
            scanner_id: str | None = None,
    ) -> None:

        if scanner_id is not None:
            self._states.pop((tag_id, scanner_id), None)
            return

        for key in list(self._states):
            if key[0] == tag_id:
                del self._states[key]

    def reset_all(self) -> None:
        self._states.clear()