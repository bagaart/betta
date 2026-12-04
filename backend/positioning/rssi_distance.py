
import math


class RSSIDistanceEstimator:
    def __init__(
        self,
        reference_rssi: float = -59.0,
        path_loss_exponent: float = 2.0,
    ):
        if not math.isfinite(reference_rssi):
            raise ValueError("reference_rssi must be finite")

        if not math.isfinite(path_loss_exponent) or path_loss_exponent <= 0:
            raise ValueError("path_loss_exponent must be greater than zero")

        self.reference_rssi = reference_rssi
        self.path_loss_exponent = path_loss_exponent

    def estimate(self, rssi: float) -> float:
        if not math.isfinite(rssi):
            raise ValueError("RSSI must be finite")

        exponent = (
            self.reference_rssi - rssi
            ) / (10.0 * self.path_loss_exponent)

        try:
            distance = 10.0 ** exponent
        except OverflowError as exc:
            raise ValueError(
                "Calculated distance is out of range"
            ) from exc

        if not math.isfinite(distance) or distance <= 0:
            raise ValueError("Invalid calculated distance")

        return distance

    def estimate_variance(
            self,
            distance: float,
            rssi_variance: float,
    ) -> float:
        if not math.isfinite(distance) or distance <= 0:
            raise ValueError("Distance must be positive and finite")

        if not math.isfinite(rssi_variance) or rssi_variance < 0:
            raise ValueError("RSSI variance must be finite and non-negative")

        coefficient = math.log(10) / (
                10.0 * self.path_loss_exponent
        )

        return (coefficient * distance) ** 2 * rssi_variance
