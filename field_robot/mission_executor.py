"""Mission execution steps for pickup and delivery with state transition guards."""

from __future__ import annotations

from typing import Any, Optional

from shared.enums import ErrorCode, MissionStatus, RobotStatus
from shared.messages import (
    BatteryReturnRequest,
    DeliveryConfirmation,
    DispatcherPort,
    PickupRequest,
    SwapStationPort,
    new_message_id,
)
from shared.models import Mission, Robot

ALLOWED_TRANSITIONS: dict[RobotStatus, set[RobotStatus]] = {
    RobotStatus.IDLE: {RobotStatus.ASSIGNED},
    RobotStatus.ASSIGNED: {
        RobotStatus.MOVING_TO_STATION,
        RobotStatus.CANCELLED,
        RobotStatus.FAILED,
    },
    RobotStatus.MOVING_TO_STATION: {
        RobotStatus.WAITING_FOR_PICKUP,
        RobotStatus.BLOCKED,
        RobotStatus.CANCELLED,
        RobotStatus.FAILED,
    },
    RobotStatus.WAITING_FOR_PICKUP: {
        RobotStatus.PICKING_UP,
        RobotStatus.MOVING_TO_CUSTOMER,
        RobotStatus.BLOCKED,
        RobotStatus.CANCELLED,
        RobotStatus.FAILED,
    },
    RobotStatus.PICKING_UP: {
        RobotStatus.MOVING_TO_CUSTOMER,
        RobotStatus.WAITING_FOR_PICKUP,
        RobotStatus.CANCELLED,
        RobotStatus.FAILED,
    },
    RobotStatus.MOVING_TO_CUSTOMER: {
        RobotStatus.DELIVERING,
        RobotStatus.BLOCKED,
        RobotStatus.CANCELLED,
        RobotStatus.FAILED,
    },
    RobotStatus.BLOCKED: {
        RobotStatus.WAITING_FOR_ROUTE,
        RobotStatus.CANCELLED,
        RobotStatus.FAILED,
    },
    RobotStatus.WAITING_FOR_ROUTE: {
        RobotStatus.MOVING_TO_STATION,
        RobotStatus.MOVING_TO_CUSTOMER,
        RobotStatus.RETURNING_TO_STATION,
        RobotStatus.CANCELLED,
        RobotStatus.FAILED,
    },
    RobotStatus.DELIVERING: {
        RobotStatus.RETURNING_TO_STATION,
        RobotStatus.COMPLETED,
        RobotStatus.CANCELLED,
        RobotStatus.FAILED,
    },
    RobotStatus.RETURNING_TO_STATION: {
        RobotStatus.COMPLETED,
        RobotStatus.BLOCKED,
        RobotStatus.CANCELLED,
        RobotStatus.FAILED,
    },
    RobotStatus.COMPLETED: {RobotStatus.IDLE},
    RobotStatus.FAILED: set(),
    RobotStatus.CANCELLED: {RobotStatus.IDLE},
}


class InvalidStateTransitionError(ValueError):
    """Raised when attempting an illegal robot state transition."""


def transition_state(robot: Robot, target: RobotStatus) -> None:
    """Validate and apply a legal RobotStatus transition."""
    if robot.status == target:
        return
    allowed = ALLOWED_TRANSITIONS.get(robot.status, set())
    if target not in allowed:
        raise InvalidStateTransitionError(
            f"Illegal state transition for {robot.robot_id}: "
            f"{robot.status.value} -> {target.value}"
        )
    robot.status = target
    robot.touch()


class MissionExecutor:
    """Handles battery pickup at Swap Station and delivery to Customer."""

    def __init__(
        self,
        dispatcher_port: DispatcherPort,
        swap_port: SwapStationPort,
        credential_ref: str = "TEST-CREDENTIAL-001",
    ) -> None:
        self._dispatcher = dispatcher_port
        self._swap = swap_port
        self._credential_ref = credential_ref
        self._delivery_message_ids: dict[str, str] = {}
        self._sent_deliveries: set[str] = set()

    def execute_pickup(self, robot: Robot, mission: Mission) -> tuple[bool, Optional[str]]:
        """Send PickupRequest and record carried_battery_id only on valid confirmation."""
        if robot.position != mission.station_id:
            return False, f"Robot {robot.robot_id} not at station {mission.station_id}"

        transition_state(robot, RobotStatus.PICKING_UP)
        req = PickupRequest(
            mission_id=mission.mission_id,
            order_id=mission.order_id,
            robot_id=robot.robot_id,
            station_id=mission.station_id,
            reservation_id=mission.reservation_id,
            battery_id=mission.battery_id,
            credential_ref=self._credential_ref,
        )

        try:
            resp: dict[str, Any] = self._swap.request_pickup(req.to_dict())
        except Exception as exc:
            transition_state(robot, RobotStatus.WAITING_FOR_PICKUP)
            return False, f"{ErrorCode.PICKUP_NOT_CONFIRMED.value}: {exc}"

        if not self._is_valid_pickup_confirmation(resp, robot, mission):
            transition_state(robot, RobotStatus.WAITING_FOR_PICKUP)
            reason = resp.get("reason") or ErrorCode.PICKUP_NOT_CONFIRMED.value
            return False, str(reason)

        confirmed_battery = resp.get("battery_id") or mission.battery_id
        if resp.get("compartment_id") and not mission.compartment_id:
            mission.compartment_id = str(resp["compartment_id"])
        robot.carried_battery_id = confirmed_battery
        mission.battery_id = confirmed_battery
        mission.status = MissionStatus.IN_PROGRESS
        transition_state(robot, RobotStatus.MOVING_TO_CUSTOMER)
        return True, None

    @staticmethod
    def _is_valid_pickup_confirmation(
        resp: dict[str, Any], robot: Robot, mission: Mission
    ) -> bool:
        if not isinstance(resp, dict) or not resp.get("success", False):
            return False
        if resp.get("mission_id") != mission.mission_id:
            return False
        if resp.get("robot_id") != robot.robot_id:
            return False
        if mission.reservation_id and resp.get("reservation_id") != mission.reservation_id:
            return False
        if mission.battery_id and resp.get("battery_id") != mission.battery_id:
            return False
        return True

    def execute_delivery(self, robot: Robot, mission: Mission) -> tuple[bool, Optional[str]]:
        """Deliver carried battery at customer_node and send idempotent confirmation."""
        if robot.position != mission.customer_node:
            return False, f"Robot {robot.robot_id} not at customer {mission.customer_node}"
        if not robot.carried_battery_id:
            return False, f"{ErrorCode.PICKUP_NOT_CONFIRMED.value}: No battery carried"
        if mission.battery_id and robot.carried_battery_id != mission.battery_id:
            return False, "Carried battery ID does not match mission battery ID"

        transition_state(robot, RobotStatus.DELIVERING)

        if mission.mission_id not in self._delivery_message_ids:
            self._delivery_message_ids[mission.mission_id] = new_message_id("DLV")
        msg_id = self._delivery_message_ids[mission.mission_id]

        confirmation = DeliveryConfirmation(
            message_id=msg_id,
            mission_id=mission.mission_id,
            order_id=mission.order_id,
            robot_id=robot.robot_id,
            battery_id=robot.carried_battery_id,
            customer_node=mission.customer_node,
            success=True,
        )

        if msg_id not in self._sent_deliveries:
            self._dispatcher.send_delivery_confirmation(confirmation.to_dict())
            self._sent_deliveries.add(msg_id)

        if mission.require_battery_return:
            robot.carried_battery_id = f"DEPLETED-{mission.battery_id or 'CUST'}"
            transition_state(robot, RobotStatus.RETURNING_TO_STATION)
            return True, None

        robot.carried_battery_id = None
        mission.status = MissionStatus.COMPLETED
        transition_state(robot, RobotStatus.COMPLETED)
        return True, None

    def execute_battery_return(self, robot: Robot, mission: Mission) -> tuple[bool, Optional[str]]:
        """Return customer's depleted battery into the reserved EMPTY compartment (R1->R4)."""
        if robot.position != mission.station_id:
            return False, f"Robot {robot.robot_id} not at station {mission.station_id}"

        req = BatteryReturnRequest(
            mission_id=mission.mission_id,
            reservation_id=mission.reservation_id,
            station_id=mission.station_id,
            robot_id=robot.robot_id,
            compartment_id=mission.compartment_id,
            depleted_battery_id=robot.carried_battery_id,
        )
        return_fn = getattr(self._swap, "return_battery", None)
        if return_fn is None:
            return False, "SwapStationPort does not support return_battery"

        resp: dict[str, Any] = return_fn(req.to_dict())
        ok = bool(resp.get("success", resp.get("ok", False)))
        if not ok:
            return False, str(resp.get("reason") or resp.get("error_code") or "RETURN_REJECTED")

        robot.carried_battery_id = None
        mission.status = MissionStatus.COMPLETED
        transition_state(robot, RobotStatus.COMPLETED)
        return True, None
