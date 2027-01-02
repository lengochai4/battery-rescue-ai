"""Mock Swap Station for standalone Field Robot Agent testing and demo."""

from __future__ import annotations

from typing import Any

from shared.enums import ErrorCode
from shared.messages import BatteryReturnConfirmation, PickupConfirmation


class MockSwapStation:
    """Validates PickupRequest reservations and partner depleted-battery returns."""

    def __init__(self, valid_reservations: dict[str, str] | None = None) -> None:
        # Maps reservation_id -> battery_id
        self._reservations: dict[str, str] = dict(valid_reservations or {})
        self.picked_up_reservations: set[str] = set()
        self.awaiting_return: dict[str, tuple[str, str]] = {}
        self.returned_batteries: list[dict[str, Any]] = []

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
            self.awaiting_return[reservation_id] = (robot_id, str(request.get("station_id", "")))

        return PickupConfirmation(
            mission_id=mission_id,
            robot_id=robot_id,
            reservation_id=reservation_id,
            battery_id=expected_battery,
            success=True,
            reason=None,
        ).to_dict()

    def handle_battery_return(self, request: dict[str, Any]) -> dict[str, Any]:
        """Verify depleted battery return into reserved EMPTY slot -> CHARGING (R1->R4)."""
        mission_id = str(request.get("mission_id", ""))
        reservation_id = request.get("reservation_id")
        station_id = str(request.get("station_id", ""))
        robot_id = str(request.get("robot_id", ""))
        compartment_id = request.get("compartment_id")

        if reservation_id and reservation_id in self.awaiting_return:
            expected_robot, expected_station = self.awaiting_return[reservation_id]
            if robot_id != expected_robot or (expected_station and station_id != expected_station):
                return BatteryReturnConfirmation(
                    mission_id=mission_id,
                    reservation_id=reservation_id,
                    station_id=station_id,
                    robot_id=robot_id,
                    compartment_id=compartment_id,
                    success=False,
                    reason=ErrorCode.RESERVATION_INVALID.value,
                ).to_dict()
            self.awaiting_return.pop(reservation_id, None)

        self.returned_batteries.append(dict(request))
        return BatteryReturnConfirmation(
            mission_id=mission_id,
            reservation_id=reservation_id,
            station_id=station_id,
            robot_id=robot_id,
            compartment_id=compartment_id,
            success=True,
            reason=None,
        ).to_dict()
