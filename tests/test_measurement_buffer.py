
from backend.positioning.measurement_buffer import MeasurementBuffer


def test_add_and_get_measurement():
    buffer = MeasurementBuffer()

    buffer.add("tag-1", "scanner-1", -52)

    measurements = buffer.get("tag-1")

    assert len(measurements) == 1
    assert measurements[0].scanner_id == "scanner-1"
    assert measurements[0].rssi == -52


def test_measurements_are_separated_by_tag():
    buffer = MeasurementBuffer()

    buffer.add("tag-1", "scanner-1", -52)
    buffer.add("tag-2", "scanner-2", -65)

    assert len(buffer.get("tag-1")) == 1
    assert len(buffer.get("tag-2")) == 1


def test_old_measurements_are_removed():
    current_time = [100.0]

    buffer = MeasurementBuffer(
        window_seconds=2.0,
        clock=lambda: current_time[0],
    )

    buffer.add("tag-1", "scanner-1", -52)

    current_time[0] = 103.0

    assert buffer.get("tag-1") == []


def test_measurements_inside_window_are_preserved():
    current_time = [100.0]

    buffer = MeasurementBuffer(
        window_seconds=2.0,
        clock=lambda: current_time[0],
    )

    buffer.add("tag-1", "scanner-1", -52)

    current_time[0] = 101.0

    assert len(buffer.get("tag-1")) == 1


def test_max_measurements_limit():
    buffer = MeasurementBuffer(max_measurements=2)

    buffer.add("tag-1", "scanner-1", -50)
    buffer.add("tag-1", "scanner-2", -60)
    buffer.add("tag-1", "scanner-3", -70)

    measurements = buffer.get("tag-1")

    assert len(measurements) == 2
    assert measurements[0].scanner_id == "scanner-2"
    assert measurements[1].scanner_id == "scanner-3"


def test_clear_tag():
    buffer = MeasurementBuffer()

    buffer.add("tag-1", "scanner-1", -52)
    buffer.clear("tag-1")

    assert buffer.get("tag-1") == []


def test_clear_all():
    buffer = MeasurementBuffer()

    buffer.add("tag-1", "scanner-1", -52)
    buffer.add("tag-2", "scanner-2", -65)

    buffer.clear_all()

    assert buffer.get("tag-1") == []
    assert buffer.get("tag-2") == []
