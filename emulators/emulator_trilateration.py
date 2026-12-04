
import asyncio
import json
import math
import random
import time
from pathlib import Path

import aiomqtt


ROOT_DIR = Path(__file__).resolve().parent
DATA_DIR = ROOT_DIR / "backend" / "data"

MQTT_HOST = "localhost"
MQTT_PORT = 1883

UPDATE_INTERVAL = 0.5
TAGS_PER_ZONE = 2

# Параметры модели RSSI — должны совпадать
# с настройками RSSIDistanceEstimator на сервере.
RSSI_AT_1M = -59.0
PATH_LOSS_EXPONENT = 2.0
RSSI_NOISE = 1.0

MOVEMENT_STEP = 0.15
MIN_DISTANCE = 0.1


def load_json(filename):
    with open(DATA_DIR / filename, encoding="utf-8") as file:
        return json.load(file)


def distance_between(x1, y1, x2, y2):
    return math.hypot(x2 - x1, y2 - y1)


def calculate_rssi(distance):
    distance = max(distance, MIN_DISTANCE)

    rssi = (
        RSSI_AT_1M
        - 10 * PATH_LOSS_EXPONENT * math.log10(distance)
    )

    return rssi + random.uniform(-RSSI_NOISE, RSSI_NOISE)


def create_tags(zones, mappings):
    zone_by_id = {
        zone["id"]: zone
        for zone in zones
    }

    tags = []
    tag_number = 1

    for mapping in mappings:
        zone_id = mapping["zone_id"]

        if zone_id not in zone_by_id:
            print(f"Предупреждение: зона {zone_id} не найдена")
            continue

        zone = zone_by_id[zone_id]
        shape = zone["shape"]

        center_x = shape["x"] + shape["width"] / 2
        center_y = shape["y"] + shape["height"] / 2

        for _ in range(TAGS_PER_ZONE):
            tags.append({
                "id": f"tag-{tag_number:03d}",
                "zone": zone,
                "x": center_x + random.uniform(-0.3, 0.3),
                "y": center_y + random.uniform(-0.3, 0.3),
            })

            tag_number += 1

    return tags


def move_tag(tag):
    shape = tag["zone"]["shape"]

    new_x = tag["x"] + random.uniform(
        -MOVEMENT_STEP,
        MOVEMENT_STEP
    )

    new_y = tag["y"] + random.uniform(
        -MOVEMENT_STEP,
        MOVEMENT_STEP
    )

    tag["x"] = max(
        shape["x"],
        min(new_x, shape["x"] + shape["width"])
    )

    tag["y"] = max(
        shape["y"],
        min(new_y, shape["y"] + shape["height"])
    )


async def main():
    scanners = load_json("scanners.json")
    zones = load_json("zones.json")
    mappings = load_json("scanner_zone_mapping.json")

    if len(scanners) < 3:
        raise ValueError(
            "Для трилатерации необходимо минимум 3 сканера"
        )

    tags = create_tags(zones, mappings)

    if not tags:
        raise ValueError("Не удалось создать метки для эмуляции")

    print("Эмулятор трилатерации запущен")
    print(f"Сканеров: {len(scanners)}")
    print(f"Зон: {len(zones)}")
    print(f"Меток: {len(tags)}")
    print(f"Интервал обновления: {UPDATE_INTERVAL} сек.")
    print(f"Уровень шума RSSI: ±{RSSI_NOISE} dBm")
    print("-" * 50)

    async with aiomqtt.Client(
        MQTT_HOST,
        port=MQTT_PORT
    ) as client:

        while True:
            for tag in tags:
                # Реальные координаты используются только
                # внутри эмулятора.
                move_tag(tag)

                detected_scanners = 0

                for scanner in scanners:
                    distance = distance_between(
                        scanner["position"]["x"],
                        scanner["position"]["y"],
                        tag["x"],
                        tag["y"],
                    )

                    # Не отправляем измерения за пределами
                    # радиуса обнаружения сканера.
                    if distance > scanner["range"]:
                        continue

                    detected_scanners += 1

                    rssi = round(
                        calculate_rssi(distance),
                        2,
                    )

                    # Сервер получает только RSSI.
                    # Координаты метки не передаются.
                    payload = {
                        "schema_version": 1,
                        "tag_id": tag["id"],
                        "timestamp": time.time(),
                        "measurements": {
                            "rssi": rssi,
                        },
                    }

                    topic = (
                        f"ips/scanners/{scanner['id']}/detections"
                    )

                    await client.publish(
                        topic,
                        json.dumps(payload),
                    )

                    print(
                        f"{tag['id']} | "
                        f"{scanner['id']} | "
                        f"RSSI: {rssi:6.2f} dBm | "
                        f"Расстояние: {distance:.2f} м"
                    )

                if detected_scanners < 3:
                    print(
                        f"{tag['id']} | "
                        f"Обнаружена только {detected_scanners} "
                        f"сканерами — недостаточно для трилатерации"
                    )

            print("-" * 50)
            await asyncio.sleep(UPDATE_INTERVAL)


if __name__ == "__main__":
    if hasattr(asyncio, "WindowsSelectorEventLoopPolicy"):
        asyncio.set_event_loop_policy(
            asyncio.WindowsSelectorEventLoopPolicy()
        )

    asyncio.run(main())
