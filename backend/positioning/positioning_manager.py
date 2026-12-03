from backend.models import DetectionPacket, TagPosition
from backend.positioning.base import BasePositioner

class PositioningManager(BasePositioner):
    def __init__(
        self,
        positioners: dict[str, BasePositioner],
        initial_mode: str = "zone",
    ):
        if not positioners:
            raise ValueError("At least one positioner is required")

        self.positioners = positioners
        self.set_mode(initial_mode)

    @property
    def mode(self) -> str:
        return self._mode

    def set_mode(self, mode: str) -> None:
        if mode not in self.positioners:
            available = ", ".join(self.positioners.keys())
            raise ValueError(
                f"Unknown positioning mode: {mode}. "
                f"Available modes: {available}"
            )

        self._mode = mode

    def register_positioner(
        self,
        mode: str,
        positioner: BasePositioner,
    ) -> None:
        if not mode:
            raise ValueError("Mode cannot be empty")
        self.positioners[mode] = positioner

    def process_detection(
        self,
        packet: DetectionPacket,
    ) -> TagPosition:
        positioner = self.positioners[self._mode]
        return positioner.process_detection(packet)