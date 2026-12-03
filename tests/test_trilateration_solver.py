
import pytest

from backend.positioning.trilateration_solver import (
    Anchor,
    TrilaterationSolver,
)

def test_solve_known_position():
    solver = TrilaterationSolver()

    anchors = [
        Anchor(0, 0, 5),
        Anchor(10, 0, 65 ** 0.5),
        Anchor(0, 10, 45 ** 0.5),
    ]

    x, y = solver.solve(anchors)

    assert x == pytest.approx(3.0)
    assert y == pytest.approx(4.0)

def test_solve_with_four_scanners():
    solver = TrilaterationSolver()

    anchors = [
        Anchor(0, 0, 5),
        Anchor(10, 0, 65 ** 0.5),
        Anchor(0, 10, 45 ** 0.5),
        Anchor(10, 10, 85 ** 0.5),
    ]

    x, y = solver.solve(anchors)

    assert x == pytest.approx(3.0)
    assert y == pytest.approx(4.0)



def test_not_enough_scanners():
    solver = TrilaterationSolver()

    anchors = [
        Anchor(0, 0, 5),
        Anchor(10, 0, 9),
    ]

    with pytest.raises(ValueError, match="At least"):
        solver.solve(anchors)


def test_degenerate_scanner_positions():
    solver = TrilaterationSolver()

    anchors = [
        Anchor(0, 0, 5),
        Anchor(5, 0, 5),
        Anchor(10, 0, 9),
    ]

    with pytest.raises(ValueError, match="degenerate"):
        solver.solve(anchors)


def test_negative_distance_is_rejected():
    solver = TrilaterationSolver()

    anchors = [
        Anchor(0, 0, 5),
        Anchor(10, 0, -1),
        Anchor(0, 10, 9),
    ]

    with pytest.raises(ValueError, match="Distance"):
        solver.solve(anchors)


def test_non_finite_coordinates_are_rejected():
    solver = TrilaterationSolver()

    anchors = [
        Anchor(0, 0, 5),
        Anchor(10, 0, 9),
        Anchor(float("nan"), 10, 9),
    ]

    with pytest.raises(ValueError, match="finite"):
        solver.solve(anchors)
