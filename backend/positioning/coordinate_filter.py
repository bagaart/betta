
import math
import time
from dataclasses import dataclass


@dataclass
class CoordinateState:
    x: float
    y: float
    vx: float = 0.0
    vy: float = 0.0
    timestamp: float = 0.0
    rejected_count: int = 0


class CoordinateFilter:
    def __init__(
        self,
        alpha: float = 0.45,
        beta: float = 0.08,
        max_speed: float = 3.0,
        outlier_threshold: float = 2.5,
        max_rejections: int = 3,
        reset_after: float = 3.0,
    ):
        if not 0 < alpha <= 1:
            raise ValueError("Invalid alpha")

        if not 0 <= beta <= 1:
            raise ValueError("Invalid beta")

        self.alpha = alpha
        self.beta = beta
        self.max_speed = max_speed
        self.outlier_threshold = outlier_threshold
        self.max_rejections = max_rejections
        self.reset_after = reset_after

        self._states: dict[str, CoordinateState] = {}

    def update(
        self,
        tag_id: str,
        x: float,
        y: float,
        timestamp: float | None = None,
    ) -> tuple[float, float]:

        if not math.isfinite(x) or not math.isfinite(y):
            raise ValueError("Invalid coordinates")

        now = timestamp if timestamp is not None else time.monotonic()

        state = self._states.get(tag_id)

        # First measurement
        if state is None:
            self._states[tag_id] = CoordinateState(
                x=x,
                y=y,
                timestamp=now,
            )
            return x, y

        dt = now - state.timestamp

        # Invalid or out-of-order timestamp
        if dt <= 0:
            return state.x, state.y

        # Reset after long absence
        if dt > self.reset_after:
            self._states[tag_id] = CoordinateState(
                x=x,
                y=y,
                timestamp=now,
            )
            return x, y

        # Predict position
        predicted_x = state.x + state.vx * dt
        predicted_y = state.y + state.vy * dt

        # Calculate prediction error
        error_x = x - predicted_x
        error_y = y - predicted_y

        error_distance = math.hypot(error_x, error_y)

        # Adaptive outlier threshold
        threshold = max(
            self.outlier_threshold,
            self.max_speed * dt + 1.5,
        )

        # Reject suspicious measurement
        if error_distance > threshold:

            state.rejected_count += 1

            if state.rejected_count >= self.max_rejections:
                # Recover if measurements remain inconsistent
                self._states[tag_id] = CoordinateState(
                    x=x,
                    y=y,
                    timestamp=now,
                )
                return x, y

            state.x = predicted_x
            state.y = predicted_y

            # Gradually reduce estimated velocity
            state.vx *= 0.8
            state.vy *= 0.8

            state.timestamp = now

            return state.x, state.y

        state.rejected_count = 0

        # Correct position
        filtered_x = predicted_x + self.alpha * error_x
        filtered_y = predicted_y + self.alpha * error_y

        # Correct velocity
        new_vx = state.vx + (self.beta / dt) * error_x
        new_vy = state.vy + (self.beta / dt) * error_y

        # Limit estimated speed
        speed = math.hypot(new_vx, new_vy)

        if speed > self.max_speed:
            scale = self.max_speed / speed
            new_vx *= scale
            new_vy *= scale

        # Save state
        state.x = filtered_x
        state.y = filtered_y
        state.vx = new_vx
        state.vy = new_vy
        state.timestamp = now

        return filtered_x, filtered_y

    def reset(self, tag_id: str):
        self._states.pop(tag_id, None)

    def reset_all(self):
        self._states.clear()
