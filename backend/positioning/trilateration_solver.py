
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
    """
    Робастная трилатерация с использованием:

    - Weighted Least Squares
    - IRLS (Iteratively Reweighted Least Squares)
    - Huber Loss
    - Gauss-Newton optimization
    - Backtracking line search
    """

    def __init__(
        self,
        min_scanners: int = 3,
        geometry_threshold: float = 1e-8,
        max_iterations: int = 100,
        tolerance: float = 1e-6,
        huber_delta: float = 0.5,
    ):
        if min_scanners < 3:
            raise ValueError("min_scanners must be at least 3")

        if geometry_threshold <= 0:
            raise ValueError("geometry_threshold must be positive")

        if max_iterations < 1:
            raise ValueError("max_iterations must be positive")

        if tolerance <= 0:
            raise ValueError("tolerance must be positive")

        if huber_delta <= 0:
            raise ValueError("huber_delta must be positive")

        self.min_scanners = min_scanners
        self.geometry_threshold = geometry_threshold
        self.max_iterations = max_iterations
        self.tolerance = tolerance
        self.huber_delta = huber_delta

    # ---------------------------------------------------------
    # Решение системы 2x2
    # ---------------------------------------------------------

    def _solve_2x2(
        self,
        a11: float,
        a12: float,
        a22: float,
        b1: float,
        b2: float,
    ) -> tuple[float, float]:

        determinant = a11 * a22 - a12 * a12

        scale = max(
            abs(a11 * a22),
            abs(a12 * a12),
            1.0,
        )

        if abs(determinant) < self.geometry_threshold * scale:
            raise ValueError(
                "Scanner geometry is degenerate or nearly collinear"
            )

        x = (b1 * a22 - b2 * a12) / determinant
        y = (a11 * b2 - a12 * b1) / determinant

        return x, y

    # ---------------------------------------------------------
    # Начальное приближение
    # ---------------------------------------------------------

    def _initial_position(
        self,
        anchors: Sequence[Anchor],
    ) -> tuple[float, float]:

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

        return self._solve_2x2(
            a11,
            a12,
            a22,
            b1,
            b2,
        )

    # ---------------------------------------------------------
    # Huber Loss
    # ---------------------------------------------------------

    def _huber_loss(self, residual: float) -> float:

        abs_residual = abs(residual)
        delta = self.huber_delta

        if abs_residual <= delta:
            return 0.5 * residual ** 2

        return delta * (
            abs_residual - 0.5 * delta
        )

    # ---------------------------------------------------------
    # Робастный вес Huber
    # ---------------------------------------------------------

    def _robust_weight(self, residual: float) -> float:

        abs_residual = abs(residual)

        if abs_residual <= self.huber_delta:
            return 1.0

        return self.huber_delta / abs_residual

    # ---------------------------------------------------------
    # Расстояние от предполагаемой позиции до сканера
    # ---------------------------------------------------------

    @staticmethod
    def _predicted_distance(
        x: float,
        y: float,
        anchor: Anchor,
    ) -> float:

        return math.hypot(
            x - anchor.x,
            y - anchor.y,
        )

    # ---------------------------------------------------------
    # Робастная функция ошибки
    # ---------------------------------------------------------

    def _error(
        self,
        x: float,
        y: float,
        anchors: Sequence[Anchor],
    ) -> float:

        total = 0.0

        for anchor in anchors:

            predicted = self._predicted_distance(
                x,
                y,
                anchor,
            )

            residual = predicted - anchor.distance

            total += (
                anchor.weight
                * self._huber_loss(residual)
            )

        return total

    # ---------------------------------------------------------
    # Диагностика сканеров
    # ---------------------------------------------------------

    def get_diagnostics(
        self,
        x: float,
        y: float,
        anchors: Sequence[Anchor],
    ) -> list[dict]:

        diagnostics = []

        for anchor in anchors:

            predicted = self._predicted_distance(
                x,
                y,
                anchor,
            )

            residual = predicted - anchor.distance

            robust_weight = self._robust_weight(
                residual
            )

            diagnostics.append({
                "scanner_x": anchor.x,
                "scanner_y": anchor.y,
                "measured_distance": anchor.distance,
                "predicted_distance": predicted,
                "residual": residual,
                "base_weight": anchor.weight,
                "robust_weight": robust_weight,
                "final_weight": (
                    anchor.weight * robust_weight
                ),
            })

        return diagnostics

    # ---------------------------------------------------------
    # Основной метод трилатерации
    # ---------------------------------------------------------

    def solve(
        self,
        anchors: Sequence[Anchor],
    ) -> tuple[float, float]:

        if len(anchors) < self.min_scanners:
            raise ValueError(
                f"At least {self.min_scanners} scanners are required"
            )

        # Проверка входных данных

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
                    "Distance must be positive"
                )

            if anchor.weight <= 0:
                raise ValueError(
                    "Weight must be positive"
                )

        # Начальное приближение

        x, y = self._initial_position(anchors)

        # IRLS + Gauss-Newton

        for _ in range(self.max_iterations):

            h11 = 0.0
            h12 = 0.0
            h22 = 0.0

            g1 = 0.0
            g2 = 0.0

            for anchor in anchors:

                dx = x - anchor.x
                dy = y - anchor.y

                predicted = max(
                    math.hypot(dx, dy),
                    1e-9,
                )

                residual = (
                    predicted - anchor.distance
                )

                # Якобиан

                jx = dx / predicted
                jy = dy / predicted

                # Робастный вес Huber

                robust_weight = self._robust_weight(
                    residual
                )

                # Комбинируем базовый и робастный веса

                weight = (
                    anchor.weight * robust_weight
                )

                # Матрица Гессе (приближённая)

                h11 += weight * jx * jx
                h12 += weight * jx * jy
                h22 += weight * jy * jy

                # Градиент

                g1 += weight * jx * residual
                g2 += weight * jy * residual

            # Решаем систему

            delta_x, delta_y = self._solve_2x2(
                h11,
                h12,
                h22,
                -g1,
                -g2,
            )

            # Проверка сходимости

            if (
                abs(delta_x) < self.tolerance
                and abs(delta_y) < self.tolerance
            ):
                break

            current_error = self._error(
                x,
                y,
                anchors,
            )

            # Backtracking Line Search

            step = 1.0
            improved = False

            while step >= 1e-5:

                new_x = x + step * delta_x
                new_y = y + step * delta_y

                new_error = self._error(
                    new_x,
                    new_y,
                    anchors,
                )

                if new_error < current_error:

                    x = new_x
                    y = new_y

                    improved = True
                    break

                step *= 0.5

            if not improved:
                break

        if not math.isfinite(x) or not math.isfinite(y):
            raise ValueError(
                "Calculated coordinates are not finite"
            )

        return x, y
