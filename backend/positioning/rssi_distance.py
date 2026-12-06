
import json
import math

from pathlib import Path
from typing import Any


class RSSIDistanceEstimator:

    def __init__(
        self,
        reference_rssi: float = -59.0,
        path_loss_exponent: float = 2.0,
        config_path: str | Path | None = None,
    ):
        self.default_parameters = {
            "reference_rssi": reference_rssi,
            "path_loss_exponent": path_loss_exponent,
        }

        self.scanner_parameters = {}

        self._validate_parameters(
            self.default_parameters,
            "default",
        )

        if config_path is not None:
            self.load_config(config_path)

    # --------------------------------------------------
    # Проверка коэффициентов
    # --------------------------------------------------

    @staticmethod
    def _validate_parameters(
        parameters: dict,
        name: str,
    ) -> None:

        reference_rssi = parameters.get("reference_rssi")
        path_loss_exponent = parameters.get(
            "path_loss_exponent"
        )

        if reference_rssi is None:
            raise ValueError(
                f"{name}: reference_rssi is missing"
            )

        if path_loss_exponent is None:
            raise ValueError(
                f"{name}: path_loss_exponent is missing"
            )

        if (
            not isinstance(reference_rssi, (int, float))
            or not math.isfinite(reference_rssi)
        ):
            raise ValueError(
                f"{name}: invalid reference_rssi"
            )

        if (
            not isinstance(path_loss_exponent, (int, float))
            or not math.isfinite(path_loss_exponent)
            or path_loss_exponent <= 0
        ):
            raise ValueError(
                f"{name}: invalid path_loss_exponent"
            )

    # --------------------------------------------------
    # Загрузка JSON
    # --------------------------------------------------

    def load_config(
        self,
        config_path: str | Path,
    ) -> None:

        path = Path(config_path)

        if not path.exists():
            raise FileNotFoundError(
                f"Calibration config not found: {path}"
            )

        try:
            with path.open("r", encoding="utf-8") as file:
                config = json.load(file)

        except json.JSONDecodeError as exc:
            raise ValueError(
                f"Invalid JSON calibration config: {path}"
            ) from exc

        if not isinstance(config, dict):
            raise ValueError(
                "Calibration config must be a JSON object"
            )

        default = config.get("default", {})
        scanners = config.get("scanners", {})

        if not isinstance(default, dict):
            raise ValueError(
                "'default' must be a JSON object"
            )

        if not isinstance(scanners, dict):
            raise ValueError(
                "'scanners' must be a JSON object"
            )

        # Значения default заменяют значения конструктора,
        # если они указаны в JSON.

        new_default = {
            **self.default_parameters,
            **default,
        }

        self._validate_parameters(
            new_default,
            "default",
        )

        new_scanners = {}

        for scanner_id, parameters in scanners.items():

            if not isinstance(parameters, dict):
                raise ValueError(
                    f"Invalid parameters for {scanner_id}"
                )

            merged = {
                **new_default,
                **parameters,
            }

            self._validate_parameters(
                merged,
                scanner_id,
            )

            new_scanners[scanner_id] = merged

        # Обновляем конфигурацию только после проверок.

        self.default_parameters = new_default
        self.scanner_parameters = new_scanners

    # --------------------------------------------------
    # Получение коэффициентов сканера
    # --------------------------------------------------

    def get_parameters(
        self,
        scanner_id: str | None = None,
    ) -> dict[str, float]:

        if scanner_id is not None:
            parameters = self.scanner_parameters.get(
                scanner_id
            )

            if parameters is not None:
                return parameters.copy()

        return self.default_parameters.copy()

    # --------------------------------------------------
    # Расчёт расстояния
    # --------------------------------------------------

    def estimate(
        self,
        rssi: float,
        scanner_id: str | None = None,
    ) -> float:

        if not math.isfinite(rssi):
            raise ValueError("RSSI must be finite")

        parameters = self.get_parameters(scanner_id)

        reference_rssi = parameters["reference_rssi"]
        path_loss_exponent = parameters[
            "path_loss_exponent"
        ]

        exponent = (
            reference_rssi - rssi
        ) / (
            10.0 * path_loss_exponent
        )

        try:
            distance = 10.0 ** exponent

        except OverflowError as exc:
            raise ValueError(
                "Calculated distance is out of range"
            ) from exc

        if not math.isfinite(distance) or distance <= 0:
            raise ValueError(
                "Invalid calculated distance"
            )

        return distance

    # --------------------------------------------------
    # Расчёт дисперсии расстояния
    # --------------------------------------------------

    def estimate_variance(
        self,
        distance: float,
        rssi_variance: float,
        scanner_id: str | None = None,
    ) -> float:

        if (
            not math.isfinite(distance)
            or distance <= 0
        ):
            raise ValueError(
                "Distance must be positive and finite"
            )

        if (
            not math.isfinite(rssi_variance)
            or rssi_variance < 0
        ):
            raise ValueError(
                "RSSI variance must be finite and non-negative"
            )

        parameters = self.get_parameters(scanner_id)

        path_loss_exponent = parameters[
            "path_loss_exponent"
        ]

        coefficient = math.log(10.0) / (
            10.0 * path_loss_exponent
        )

        return (
            coefficient * distance
        ) ** 2 * rssi_variance

    # --------------------------------------------------
    # Информация о загруженных коэффициентах
    # --------------------------------------------------

    def log_configuration(self, logger) -> None:

        logger.info(
            "DEFAULT RSSI CALIBRATION: %s",
            self.default_parameters,
        )

        for scanner_id, parameters in (
            self.scanner_parameters.items()
        ):
            logger.info(
                "SCANNER CALIBRATION: scanner=%s parameters=%s",
                scanner_id,
                parameters,
            )
