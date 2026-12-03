
import pytest

from backend.positioning.rssi_distance import RSSIDistanceEstimator


def test_reference_rssi_equals_one_meter():
    estimator = RSSIDistanceEstimator()

    assert estimator.estimate(-59.0) == pytest.approx(1.0)


def test_weaker_signal_means_greater_distance():
    estimator = RSSIDistanceEstimator()

    distance = estimator.estimate(-79.0)

    assert distance == pytest.approx(10.0)


def test_stronger_signal_means_smaller_distance():
    estimator = RSSIDistanceEstimator()

    distance = estimator.estimate(-39.0)

    assert distance == pytest.approx(0.1)


def test_custom_parameters():
    estimator = RSSIDistanceEstimator(
        reference_rssi=-60.0,
        path_loss_exponent=3.0,
    )

    assert estimator.estimate(-60.0) == pytest.approx(1.0)


def test_invalid_path_loss_exponent():
    with pytest.raises(ValueError):
        RSSIDistanceEstimator(path_loss_exponent=0)


def test_non_finite_rssi():
    estimator = RSSIDistanceEstimator()

    with pytest.raises(ValueError):
        estimator.estimate(float("nan"))
