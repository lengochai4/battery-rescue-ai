"""Mock Swap Station for standalone Field Robot Agent testing and demo."""

from __future__ import annotations

from typing import Any

from shared.enums import ErrorCode
from shared.messages import PickupConfirmation


class MockSwapStation:
    """Validates PickupRequest reservations and issues PickupConfirmation."""

    def __init__(self, valid_reservations: dict[str, str] | None = None) -> None:
        # Maps reservation_id -> battery_id
        self._reservations: dict[str, str] = dict(valid_reservations or {})
        self.picked_up_reservations: set[str] = set()

    def add_reservation(self, reservation_id: str, battery_id: str) -> None:
        self._reservations[reservation_id] = battery_id

    def handle_pickup_request(self, request: dict[str, Any]) -> dict[str, Any]:
        mission_id = str(request.get("mission_id", ""))
        robot_id = str(request.get("robot_id", ""))
        reservation_id = request.get("reservation_id")
        battery_id = request.get("battery_id")
        credential_ref = request.get("credential_ref")

        if not credential_ref:
            return PickupConfirmation(
                mission_id=mission_id,
                robot_id=robot_id,
                reservation_id=reservation_id,
                battery_id=battery_id,
                success=False,
                reason=ErrorCode.PICKUP_NOT_CONFIRMED.value,
            ).to_dict()

        if reservation_id and reservation_id not in self._reservations:
            return PickupConfirmation(
                mission_id=mission_id,
                robot_id=robot_id,
                reservation_id=reservation_id,
                battery_id=battery_id,
                success=False,
                reason=ErrorCode.RESERVATION_INVALID.value,
            ).to_dict()

        expected_battery = self._reservations.get(reservation_id or "", battery_id)
        if battery_id and expected_battery and battery_id != expected_battery:
            return PickupConfirmation(
                mission_id=mission_id,
                robot_id=robot_id,
                reservation_id=reservation_id,
                battery_id=battery_id,
                success=False,
                reason=ErrorCode.RESERVATION_INVALID.value,
            ).to_dict()

        if reservation_id:
            self.picked_up_reservations.add(reservation_id)

        return PickupConfirmation(
            mission_id=mission_id,
            robot_id=robot_id,
            reservation_id=reservation_id,
            battery_id=expected_battery,
            success=True,
            reason=None,
        ).to_dict()
