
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

        return 10.0 ** exponent
