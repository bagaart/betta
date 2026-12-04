
import asyncio
import json
import random
import sys
import time
import argparse
import math
import logging

from aiomqtt import Client


MQTT_HOST = "localhost"
MQTT_PORT = 1883

# Условная модель BLE-сигнала
REFERENCE_RSSI = -59.0
PATH_LOSS_EXPONENT = 2.2

INTERVAL = 0.5

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s | %(message)s",
)

logger = logging.getLogger(__name__)


class MQTTEmulator:
    def __init__(
        self,
        scanner_id: str,
        tag_id: str,
        distance: float,
        hostname: str = MQTT_HOST,
        port: int = MQTT_PORT,
    ):
        self.scanner_id = scanner_id
        self.tag_id = tag_id
        self.distance = distance
        self.hostname = hostname
        self.port = port

        self.topic = f"ips/scanners/{scanner_id}/detections"

    def generate_rssi(self) -> float:
        """
        Генерирует RSSI по модели распространения сигнала.
        """

        base_rssi = (
            REFERENCE_RSSI
            - 10 * PATH_LOSS_EXPONENT * math.log10(
                self.distance
            )
        )

        # Имитация колебаний сигнала.
        noise = random.gauss(0, 2.0)

        return round(base_rssi + noise, 2)

    async def run(self):
        logger.info("Connecting to MQTT %s:%s", self.hostname, self.port)

        async with Client(
            self.hostname,
            port=self.port,
        ) as client:

            logger.info("MQTT connected")
            logger.info("Topic: %s", self.topic)
            logger.info("Scanner: %s", self.scanner_id)
            logger.info("Tag: %s", self.tag_id)
            logger.info("Distance: %.2f m", self.distance)

            while True:
                rssi = self.generate_rssi()

                payload = {
                    "schema_version": 1,
                    "tag_id": self.tag_id,
                    "timestamp": time.time(),
                    "measurements": {
                        "rssi": rssi
                    }
                }

                await client.publish(
                    self.topic,
                    json.dumps(payload),
                )

                logger.info(
                    "Published | distance=%.2fm | RSSI=%.2f dBm",
                    self.distance,
                    rssi,
                )

                await asyncio.sleep(INTERVAL)


async def main():
    parser = argparse.ArgumentParser(
        description="MQTT BLE scanner emulator"
    )

    parser.add_argument(
        "--scanner",
        default="scanner-1",
    )

    parser.add_argument(
        "--tag",
        default="tag-1",
    )

    parser.add_argument(
        "--distance",
        type=float,
        default=1.0,
    )

    parser.add_argument(
        "--host",
        default=MQTT_HOST,
    )

    parser.add_argument(
        "--port",
        type=int,
        default=MQTT_PORT,
    )

    args = parser.parse_args()

    if not math.isfinite(args.distance) or args.distance <= 0:
        parser.error("--distance must be greater than zero")

    emulator = MQTTEmulator(
        scanner_id=args.scanner,
        tag_id=args.tag,
        distance=args.distance,
        hostname=args.host,
        port=args.port,
    )

    await emulator.run()

if sys.platform == "win32":
    asyncio.set_event_loop_policy(
        asyncio.WindowsSelectorEventLoopPolicy()
    )

if __name__ == "__main__":
    try:
        asyncio.run(main())
    except KeyboardInterrupt:
        print("\nEmulator stopped.")
