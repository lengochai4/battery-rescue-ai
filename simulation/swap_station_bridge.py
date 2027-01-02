"""Bridge adapter connecting FieldRobotAgent (SwapStationPort) to real SwapStationAgent."""

from __future__ import annotations

from typing import Any, Optional

from core.swap_station import (
    Battery,
    BatteryRequest,
    BatteryReturnRequest as SwapReturnRequest,
    BatteryType,
    PickupRequest as SwapPickupRequest,
    ReservationTicket,
    SwapStationAgent,
)
from shared.enums import ErrorCode
from shared.messages import BatteryReturnConfirmation, PickupConfirmation


class RealSwapStationBridge:
    """Translates between FieldRobotAgent contracts and core.swap_station.SwapStationAgent."""

    def __init__(self, swap_agent: SwapStationAgent) -> None:
        self.swap_agent = swap_agent
        # Private in-memory ticket store (never logged): reservation_id -> ReservationTicket
        self._tickets: dict[str, ReservationTicket] = {}
        self.requests: list[dict[str, Any]] = []
        self.return_requests: list[dict[str, Any]] = []

    def reserve_battery(
        self,
        request_id: str,
        robot_id: str,
        battery_type: BatteryType = BatteryType.LFP_48V,
        min_soc: float = 80.0,
        preferred_stations: list[str] | None = None,
        target_coords: tuple[float, float] | None = None,
        ttl_seconds: float = 300.0,
    ) -> tuple[bool, Optional[ReservationTicket], Optional[str]]:
        """Run SwapStationAgent CSP & reservation (Phases A -> M)."""
        req = BatteryRequest(
            request_id=request_id,
            robot_id=robot_id,
            battery_type=battery_type,
            min_soc=min_soc,
            preferred_stations=list(preferred_stations or []),
            target_coords=target_coords,
            ttl_seconds=ttl_seconds,
        )
        resp = self.swap_agent.handle_battery_request(req)
        if not resp.ok or resp.ticket is None:
            reason = resp.error_code.value if resp.error_code else "NO_SUITABLE_BATTERY"
            return False, None, reason

        self._tickets[resp.ticket.reservation_id] = resp.ticket
        return True, resp.ticket, None

    def request_pickup(self, request: dict[str, Any]) -> dict[str, Any]:
        """Handle FieldRobotAgent PickupRequest via SwapStationAgent (Phases N -> U)."""
        self.requests.append({k: v for k, v in request.items() if k != "credential_ref"})
        mission_id = str(request.get("mission_id", ""))
        robot_id = str(request.get("robot_id", ""))
        reservation_id = str(request.get("reservation_id") or "")

        ticket = self._tickets.get(reservation_id)
        if ticket is None:
            return PickupConfirmation(
                mission_id=mission_id,
                robot_id=robot_id,
                reservation_id=reservation_id or None,
                battery_id=request.get("battery_id"),
                success=False,
                reason=ErrorCode.RESERVATION_INVALID.value,
            ).to_dict()

        resp = self.swap_agent.handle_robot_pickup(
            SwapPickupRequest(
                reservation_id=reservation_id,
                station_id=ticket.station_id,
                robot_id=robot_id,
                pin_code=ticket.pickup_pin,
            )
        )
        out = PickupConfirmation(
            mission_id=mission_id,
            robot_id=robot_id,
            reservation_id=reservation_id,
            battery_id=resp.battery.battery_id if resp.battery else request.get("battery_id"),
            success=resp.ok,
            reason=resp.error_code.value if resp.error_code else None,
        ).to_dict()
        out["compartment_id"] = resp.compartment_id or ticket.compartment_id
        return out

    def return_battery(self, request: dict[str, Any]) -> dict[str, Any]:
        """Handle FieldRobotAgent depleted battery return via SwapStationAgent (Phases R1 -> R4)."""
        self.return_requests.append(dict(request))
        mission_id = str(request.get("mission_id", ""))
        robot_id = str(request.get("robot_id", ""))
        reservation_id = str(request.get("reservation_id") or "")

        ticket = self._tickets.get(reservation_id)
        if ticket is None:
            return BatteryReturnConfirmation(
                mission_id=mission_id,
                reservation_id=reservation_id or None,
                station_id=str(request.get("station_id", "")),
                robot_id=robot_id,
                compartment_id=request.get("compartment_id"),
                success=False,
                reason=ErrorCode.RESERVATION_INVALID.value,
            ).to_dict()

        depleted_id = str(request.get("depleted_battery_id") or f"DEPLETED-{ticket.battery_id}")
        depleted = Battery(
            battery_id=depleted_id,
            battery_type=ticket.battery_type,
            soc=4.0,
            soh=90.0,
            temperature=31.0,
        )
        resp = self.swap_agent.handle_depleted_battery_return(
            SwapReturnRequest(
                reservation_id=reservation_id,
                station_id=ticket.station_id,
                robot_id=robot_id,
                compartment_id=str(request.get("compartment_id") or ticket.compartment_id),
                depleted_battery=depleted,
            )
        )
        return BatteryReturnConfirmation(
            mission_id=mission_id,
            reservation_id=reservation_id,
            station_id=ticket.station_id,
            robot_id=robot_id,
            compartment_id=resp.compartment_id or ticket.compartment_id,
            success=resp.ok,
            reason=resp.error_code.value if resp.error_code else None,
        ).to_dict()
