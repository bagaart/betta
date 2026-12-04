import asyncio
import json
import logging
import math
import argparse
import statistics
import sys

from collections import defaultdict
from aioconsole import ainput
from aiomqtt import Client


MQTT_HOST = "localhost"
MQTT_PORT = 1883
MQTT_TOPIC = "ips/scanners/+/detections"

DEFAULT_DURATION = 120

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s | %(levelname)s | %(message)s",
)

logger = logging.getLogger(__name__)


class RSSICalibrator:
    def __init__(
        self,
        scanner_id: str,
        tag_id: str,
        duration: int = DEFAULT_DURATION,
        hostname: str = MQTT_HOST,
        port: int = MQTT_PORT,
    ):
        if duration <= 0:
            raise ValueError("Duration must be positive")

        self.scanner_id = scanner_id
        self.tag_id = tag_id
        self.duration = duration
        self.hostname = hostname
        self.port = port

        # Все собранные измерения по расстояниям.
        self.results: dict[float, list[float]] = defaultdict(list)

        # Текущее измерение.
        self.active_distance: float | None = None
        self.active_samples: list[float] = []

        self.selected_distance = 1.0
        self.measurement_started = 0.0

        self.timer_task: asyncio.Task | None = None

    async def run(self):
        print("\n========== RSSI CALIBRATOR ==========")
        print(f"MQTT: {self.hostname}:{self.port}")
        print(f"Scanner: {self.scanner_id}")
        print(f"Tag: {self.tag_id}")
        print(f"Measurement duration: {self.duration} seconds")
        print("=====================================\n")

        async with Client(
            self.hostname,
            port=self.port,
        ) as client:

            await client.subscribe(MQTT_TOPIC)

            logger.info("Connected to MQTT")
            logger.info("Subscribed to %s", MQTT_TOPIC)

            listener_task = asyncio.create_task(
                self._listen(client)
            )

            try:
                await self._keyboard_loop()
            finally:
                if self.active_distance is not None:
                    await self._finish_measurement()

                listener_task.cancel()

                try:
                    await listener_task
                except asyncio.CancelledError:
                    pass

    async def _listen(self, client):
        async for message in client.messages:
            self._process_message(message)

    def _process_message(self, message):
        if self.active_distance is None:
            return

        topic = str(message.topic)
        parts = topic.split("/")

        if (
            len(parts) != 4
            or parts[0] != "ips"
            or parts[1] != "scanners"
            or parts[2] != self.scanner_id
            or parts[3] != "detections"
        ):
            return

        try:
            payload = json.loads(
                message.payload.decode("utf-8")
            )
        except (UnicodeDecodeError, json.JSONDecodeError):
            return

        if not isinstance(payload, dict):
            return

        # Фильтруем только нужную BLE-метку.
        if payload.get("tag_id") != self.tag_id:
            return

        measurements = payload.get("measurements")

        if not isinstance(measurements, dict):
            return

        rssi = measurements.get("rssi")

        if (
            isinstance(rssi, bool)
            or not isinstance(rssi, (int, float))
            or not math.isfinite(rssi)
            or rssi > 0
        ):
            return

        rssi = float(rssi)

        self.active_samples.append(rssi)

        print(
            f"\rDistance: {self.active_distance:.1f} m | "
            f"Samples: {len(self.active_samples)} | "
            f"RSSI: {rssi:.1f} dBm   ",
            end="",
            flush=True,
        )

    async def _keyboard_loop(self):
        self._print_menu()

        while True:
            try:
                command = (await ainput("\nCommand: ")).strip().lower()
            except (EOFError, KeyboardInterrupt):
                break

            if command in ("1", "2", "3", "4"):
                distance = float(command)
                self.selected_distance = distance

                await self._start_measurement(distance)

            elif command == "s":
                await self._start_measurement(
                    self.selected_distance
                )

            elif command == "":
                if self.active_distance is not None:
                    await self._finish_measurement()
                else:
                    print("No active measurement.")

            elif command == "r":
                self.calculate()

            elif command == "q":
                print("Exiting...")
                break

            elif command == "h":
                self._print_menu()

            else:
                print("Unknown command. Press h for help.")

    def _print_menu(self):
        print(
            """
Controls:
  1 - Start measurement at 1 meter
  2 - Start measurement at 2 meters
  3 - Start measurement at 3 meters
  4 - Start measurement at 4 meters
  s - Start measurement at selected distance
  Enter - Stop current measurement
  r - Calculate calibration coefficients
  h - Show help
  q - Quit

"""
        )

    async def _start_measurement(self, distance: float):
        if self.active_distance is not None:
            print(
                "\nA measurement is already running. "
                "Press Enter to stop it first."
            )
            return

        self.selected_distance = distance
        self.active_distance = distance
        self.active_samples = []
        self.measurement_started = (
            asyncio.get_running_loop().time()
        )

        print("\n")
        print("=" * 45)
        print(f"STARTING MEASUREMENT: {distance:.1f} METERS")
        print(f"Duration: {self.duration} seconds")
        print("=" * 45)

        self.timer_task = asyncio.create_task(
            self._measurement_timer()
        )

    async def _measurement_timer(self):
        try:
            await asyncio.sleep(self.duration)
            print("\nMeasurement time completed.")
            await self._finish_measurement()
        except asyncio.CancelledError:
            pass

    async def _finish_measurement(self):
        if self.active_distance is None:
            return

        distance = self.active_distance
        samples = self.active_samples.copy()

        self.active_distance = None
        self.active_samples = []

        timer = self.timer_task
        self.timer_task = None

        if (
            timer is not None
            and timer is not asyncio.current_task()
        ):
            timer.cancel()

        if samples:
            self.results[distance].extend(samples)

        print("\n")
        print("=" * 45)
        print(f"MEASUREMENT FINISHED: {distance:.1f} METERS")
        print(f"Collected samples: {len(samples)}")

        if samples:
            print(
                f"Average RSSI: "
                f"{statistics.mean(samples):.2f} dBm"
            )
            print(
                f"Median RSSI: "
                f"{statistics.median(samples):.2f} dBm"
            )
        else:
            print("No RSSI samples collected.")

        print("=" * 45)

        self._print_results()

    @staticmethod
    def _filter_outliers(samples: list[float]) -> list[float]:
        if len(samples) < 5:
            return samples.copy()

        median = statistics.median(samples)

        deviations = [
            abs(value - median)
            for value in samples
        ]

        mad = statistics.median(deviations)

        if mad == 0:
            return samples.copy()

        threshold = 3.0 * 1.4826 * mad

        filtered = [
            value
            for value in samples
            if abs(value - median) <= threshold
        ]

        return filtered if filtered else samples.copy()

    def _print_results(self):
        print("\nCollected measurements:")

        if not self.results:
            print("No measurements yet.")
            return

        print("-" * 55)
        print(
            f"{'Distance':<12}"
            f"{'Samples':<12}"
            f"{'Mean RSSI':<15}"
            f"{'Median RSSI':<15}"
        )
        print("-" * 55)

        for distance in sorted(self.results):
            samples = self._filter_outliers(
                self.results[distance]
            )

            print(
                f"{distance:<12.1f}"
                f"{len(samples):<12}"
                f"{statistics.mean(samples):<15.2f}"
                f"{statistics.median(samples):<15.2f}"
            )

        print("-" * 55)

    def calculate(self):
        if self.active_distance is not None:
            print(
                "\nStop the current measurement "
                "before calculating."
            )
            return

        if len(self.results) < 2:
            print(
                "\nNeed measurements at least at "
                "two different distances."
            )
            return

        # Формируем точки:
        # x = log10(distance)
        # y = mean RSSI
        points = []

        for distance, raw_samples in sorted(self.results.items()):
            samples = self._filter_outliers(raw_samples)

            if len(samples) < 2:
                print(
                    f"Not enough samples at {distance} m."
                )
                return

            x = math.log10(distance)
            y = statistics.mean(samples)

            points.append((x, y))

        # Линейная регрессия:
        # RSSI = intercept + slope * log10(distance)

        xs = [point[0] for point in points]
        ys = [point[1] for point in points]

        mean_x = statistics.mean(xs)
        mean_y = statistics.mean(ys)

        denominator = sum(
            (x - mean_x) ** 2 for x in xs
        )

        if denominator == 0:
            print("Distances must be different.")
            return

        slope = sum(
            (x - mean_x) * (y - mean_y)
            for x, y in points
        ) / denominator

        intercept = mean_y - slope * mean_x

        path_loss_exponent = -slope / 10.0
        reference_rssi = intercept

        if (
            not math.isfinite(path_loss_exponent)
            or path_loss_exponent <= 0
        ):
            print(
                "\nInvalid calibration result: "
                "path_loss_exponent <= 0."
            )
            print(
                "Check measurements, distances and "
                "measurement conditions."
            )
            return

        # R squared
        predicted = [
            intercept + slope * x
            for x in xs
        ]

        ss_res = sum(
            (actual - estimate) ** 2
            for actual, estimate in zip(ys, predicted)
        )

        ss_tot = sum(
            (actual - mean_y) ** 2
            for actual in ys
        )

        r_squared = (
            1.0 - ss_res / ss_tot
            if ss_tot > 0
            else 1.0
        )

        print("\n")
        print("=" * 55)
        print("RSSI CALIBRATION RESULT")
        print("=" * 55)

        print(f"Reference RSSI (1m): {reference_rssi:.2f} dBm")
        print(f"Path loss exponent:  {path_loss_exponent:.4f}")
        print(f"R²:                  {r_squared:.4f}")

        print("\nUse these parameters in your application:\n")

        print("RSSIDistanceEstimator(")
        print(f"    reference_rssi={reference_rssi:.2f},")
        print(f"    path_loss_exponent={path_loss_exponent:.4f},")
        print(")")

        print("\n" + "=" * 55)

        if r_squared < 0.7:
            print(
                "WARNING: Low R². Measurements may be noisy "
                "or the environment may not follow the model well."
            )


async def main():
    parser = argparse.ArgumentParser(
        description="Interactive MQTT RSSI calibrator"
    )

    parser.add_argument(
        "--scanner",
        required=True,
        help="Scanner ID",
    )

    parser.add_argument(
        "--tag",
        required=True,
        help="BLE tag ID",
    )

    parser.add_argument(
        "--duration",
        type=int,
        default=DEFAULT_DURATION,
        help="Measurement duration in seconds (default: 120)",
    )

    parser.add_argument(
        "--host",
        default=MQTT_HOST,
        help="MQTT host",
    )

    parser.add_argument(
        "--port",
        type=int,
        default=MQTT_PORT,
        help="MQTT port",
    )

    args = parser.parse_args()

    calibrator = RSSICalibrator(
        scanner_id=args.scanner,
        tag_id=args.tag,
        duration=args.duration,
        hostname=args.host,
        port=args.port,
    )

    await calibrator.run()

if sys.platform == "win32":
    asyncio.set_event_loop_policy(
        asyncio.WindowsSelectorEventLoopPolicy()
    )

if __name__ == "__main__":
    try:
        asyncio.run(main())
    except KeyboardInterrupt:
        print("\nProgram interrupted.")
    except Exception:
        logger.exception("Calibration error")
