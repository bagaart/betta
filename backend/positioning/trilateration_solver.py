import math
from collections.abc import Sequence
from dataclasses import dataclass

@dataclass
class Anchor:
    x: float
    y: float
    distance: float
    weight: float = 1.0

class TrilaterationSolver:
    def __init__(self, min_scanners: int =3, geometry_threshold: float = 1e-6,):
        if min_scanners < 3:
            raise ValueError("min_scanners must be at least 3")
        if geometry_threshold <= 0:
            raise ValueError(
                "geometry_threshold must be positive"
            )

        self.min_scanners = min_scanners
        self.geometry_threshold = geometry_threshold

    def solve(self, anchors: Sequence[Anchor]) -> tuple[float, float]:
        if len(anchors) < self.min_scanners:
            raise ValueError(
                f"At least {self.min_scanners} scanners are required"
            )

        for anchor in anchors:
            values = (
                anchor.x,
                anchor.y,
                anchor.distance,
                anchor.weight,
            )

            if not all(math.isfinite(v) for v in values):
                raise ValueError(
                    "Anchor values must be finite"
                )

            if anchor.distance <= 0:
                raise ValueError(
                    "Distance must be greater than zero"
                )

            if anchor.weight <= 0:
                raise ValueError(
                    "Anchor weight must be greater than zero"
                )

        reference = anchors[0]

        x1 = reference.x
        y1 = reference.y
        d1 = reference.distance

        a11 = 0.0
        a12 = 0.0
        a22 = 0.0

        b1 = 0.0
        b2 = 0.0

        for anchor in anchors[1:]:
            dx = anchor.x - x1
            dy = anchor.y - y1

            row_x = 2.0 * dx
            row_y = 2.0 * dy

            target = (
                    d1 ** 2
                    - anchor.distance ** 2
                    + anchor.x ** 2
                    - x1 ** 2
                    + anchor.y ** 2
                    - y1 ** 2
            )

            weight = anchor.weight

            a11 += weight * row_x * row_x
            a12 += weight * row_x * row_y
            a22 += weight * row_y * row_y

            b1 += weight * row_x * target
            b2 += weight * row_y * target

        determinant = a11 * a22 - a12 * a12

        scale = max(
            a11 * a22,
            a12 * a12,
            1.0,
        )

        if determinant <= self.geometry_threshold * scale:
            raise ValueError(
                "Scanner positions are degenerate for 2D trilateration"
            )

        x = (
                    b1 * a22 - b2 * a12
            ) / determinant

        y = (
                    a11 * b2 - a12 * b1
            ) / determinant

        if not math.isfinite(x) or not math.isfinite(y):
            raise ValueError(
                "Calculated position is not finite"
            )

        return x, y