
import asyncio
import json
import math
import random
import sys
import time
from pathlib import Path

import aiomqtt


# ============================================================
# CONFIGURATION
# ============================================================

ROOT_DIR = Path(__file__).resolve().parent
DATA_DIR = ROOT_DIR / "backend" / "data"

MQTT_HOST = "localhost"
MQTT_PORT = 1883

UPDATE_INTERVAL = 0.5

# RSSI model parameters
RSSI_AT_1M = -59.0
PATH_LOSS_EXPONENT = 2.0

# Gaussian noise parameters
FAST_NOISE_SIGMA = 2.0
SLOW_NOISE_SIGMA = 1.5
NOISE_CORRELATION = 0.85

# Additional noise depending on distance
DISTANCE_NOISE_FACTOR = 0.15

# Maximum simulation distance
SIMULATION_RANGE = 10.0

# Fixed tag coordinates
FIXED_TAGS = {
    "tag-001": {"x": 5.0, "y": 2.0},
    # "tag-002": {"x": 5.0, "y": 8.0},
    # "tag-003": {"x": 10.0, "y": 2.0},
    # "tag-004": {"x": 10.0, "y": 8.0},
}


# ============================================================
# RSSI MODEL
# ============================================================

class RSSIModel:
    """
    BLE RSSI simulation model.

    Combines:
    1. Log-distance path loss model.
    2. Correlated Gaussian noise (AR(1)).
    3. Fast Gaussian fluctuations.
    4. Distance-dependent noise.

    Each tag/scanner pair has independent noise state.
    """

    def __init__(
        self,
        rssi_at_1m: float = RSSI_AT_1M,
        path_loss_exponent: float = PATH_LOSS_EXPONENT,
        fast_noise_sigma: float = FAST_NOISE_SIGMA,
        slow_noise_sigma: float = SLOW_NOISE_SIGMA,
        correlation: float = NOISE_CORRELATION,
        distance_noise_factor: float = DISTANCE_NOISE_FACTOR,
    ):
        if not 0 <= correlation < 1:
            raise ValueError(
                "correlation must be in range [0, 1)"
            )

        if fast_noise_sigma < 0 or slow_noise_sigma < 0:
            raise ValueError("Noise sigma cannot be negative")

        if distance_noise_factor < 0:
            raise ValueError(
                "distance_noise_factor cannot be negative"
            )

        self.rssi_at_1m = rssi_at_1m
        self.path_loss_exponent = path_loss_exponent

        self.fast_noise_sigma = fast_noise_sigma
        self.slow_noise_sigma = slow_noise_sigma
        self.correlation = correlation
        self.distance_noise_factor = distance_noise_factor

        # Stores slow noise for each tag/scanner pair
        self.slow_noise = {}

    def calculate(
        self,
        tag_id: str,
        scanner_id: str,
        distance: float,
    ) -> float:

        distance = max(distance, 0.1)

        # ----------------------------------------------------
        # 1. Base RSSI using log-distance path loss model
        # ----------------------------------------------------

        mean_rssi = (
            self.rssi_at_1m
            - 10
            * self.path_loss_exponent
            * math.log10(distance)
        )

        # ----------------------------------------------------
        # 2. Slow correlated Gaussian noise (AR(1))
        # ----------------------------------------------------

        key = (tag_id, scanner_id)

        previous_noise = self.slow_noise.get(key, 0.0)

        alpha = self.correlation

        new_noise = (
            alpha * previous_noise
            + math.sqrt(1 - alpha ** 2)
            * random.gauss(0, self.slow_noise_sigma)
        )

        self.slow_noise[key] = new_noise

        # ----------------------------------------------------
        # 3. Fast Gaussian noise
        # ----------------------------------------------------

        fast_sigma = (
            self.fast_noise_sigma
            + self.distance_noise_factor * distance
        )

        fast_noise = random.gauss(0, fast_sigma)

        # ----------------------------------------------------
        # 4. Calculate final RSSI
        # ----------------------------------------------------

        rssi = mean_rssi + new_noise + fast_noise

        return rssi


# ============================================================
# UTILITY FUNCTIONS
# ============================================================

def load_json(filename: str):
    with open(
        DATA_DIR / filename,
        encoding="utf-8",
    ) as file:
        return json.load(file)


def distance_between(
    x1: float,
    y1: float,
    x2: float,
    y2: float,
) -> float:

    return math.hypot(
        x2 - x1,
        y2 - y1,
    )


def create_tags():
    """Creates four tags with fixed coordinates."""

    return [
        {
            "id": tag_id,
            "x": coords["x"],
            "y": coords["y"],
        }
        for tag_id, coords in FIXED_TAGS.items()
    ]


# ============================================================
# MAIN SIMULATION
# ============================================================

async def main():

    scanners = load_json("scanners.json")

    if len(scanners) < 3:
        raise ValueError(
            "Trilateration requires at least 3 scanners"
        )

    tags = create_tags()

    # Initialize RSSI model
    rssi_model = RSSIModel()

    # --------------------------------------------------------
    # Print configuration
    # --------------------------------------------------------

    print("=" * 70)
    print("BLE RSSI EMULATOR / TRILATERATION")
    print("=" * 70)

    print(f"Scanners: {len(scanners)}")
    print(f"Tags: {len(tags)}")

    print(f"Update interval: {UPDATE_INTERVAL} sec")
    print(f"Simulation range: {SIMULATION_RANGE} m")

    print("\nRSSI MODEL:")
    print(f"RSSI at 1 meter: {RSSI_AT_1M} dBm")
    print(f"Path loss exponent: {PATH_LOSS_EXPONENT}")

    print(f"Fast noise sigma: {FAST_NOISE_SIGMA} dBm")
    print(f"Slow noise sigma: {SLOW_NOISE_SIGMA} dBm")
    print(f"Noise correlation: {NOISE_CORRELATION}")
    print(f"Distance noise factor: {DISTANCE_NOISE_FACTOR}")

    # --------------------------------------------------------
    # Print scanner coordinates
    # --------------------------------------------------------

    print("\nSCANNER COORDINATES:")

    for scanner in scanners:

        position = scanner["position"]

        print(
            f"{scanner['id']} | "
            f"X={position['x']:.2f} | "
            f"Y={position['y']:.2f}"
        )

    # --------------------------------------------------------
    # Print tag coordinates
    # --------------------------------------------------------

    print("\nFIXED TAG COORDINATES:")

    for tag in tags:

        print(
            f"{tag['id']} | "
            f"X={tag['x']:.2f} | "
            f"Y={tag['y']:.2f}"
        )

    print("\nSTARTING MQTT TRANSMISSION")
    print("=" * 70)

    # --------------------------------------------------------
    # MQTT connection
    # --------------------------------------------------------

    async with aiomqtt.Client(
        MQTT_HOST,
        port=MQTT_PORT,
    ) as client:

        iteration = 0

        while True:

            iteration += 1

            print(f"\nCYCLE #{iteration}")

            # ------------------------------------------------
            # Iterate over tags and scanners
            # ------------------------------------------------

            for tag in tags:

                for scanner in scanners:

                    scanner_position = scanner["position"]

                    distance = distance_between(
                        scanner_position["x"],
                        scanner_position["y"],
                        tag["x"],
                        tag["y"],
                    )

                    # Ignore scanners outside simulation range
                    if distance > SIMULATION_RANGE:
                        continue

                    # ----------------------------------------
                    # Generate RSSI
                    # ----------------------------------------

                    rssi = rssi_model.calculate(
                        tag_id=tag["id"],
                        scanner_id=scanner["id"],
                        distance=distance,
                    )

                    rssi = round(rssi, 2)

                    # ----------------------------------------
                    # Create MQTT payload
                    # ----------------------------------------

                    payload = {
                        "schema_version": 1,
                        "tag_id": tag["id"],
                        "timestamp": time.time(),
                        "measurements": {
                            "rssi": rssi,
                        },
                    }

                    topic = (
                        f"ips/scanners/"
                        f"{scanner['id']}/detections"
                    )

                    # ----------------------------------------
                    # Publish MQTT message
                    # ----------------------------------------

                    await client.publish(
                        topic,
                        json.dumps(payload),
                    )

                    # ----------------------------------------
                    # Print measurement
                    # ----------------------------------------

                    print(
                        f"{tag['id']} | "
                        f"{scanner['id']} | "
                        f"RSSI: {rssi:7.2f} dBm | "
                        f"Distance: {distance:.2f} m | "
                        f"True position: "
                        f"({tag['x']:.2f}, {tag['y']:.2f})"
                    )

            print("-" * 70)

            await asyncio.sleep(UPDATE_INTERVAL)


# ============================================================
# ENTRY POINT
# ============================================================

if __name__ == "__main__":

    if sys.platform == "win32":

        asyncio.set_event_loop_policy(
            asyncio.WindowsSelectorEventLoopPolicy()
        )

    try:
        asyncio.run(main())

    except KeyboardInterrupt:
        print("\nEmulator stopped by user.")

    except aiomqtt.MqttError as error:
        print(f"\nMQTT connection error: {error}")
        raise
