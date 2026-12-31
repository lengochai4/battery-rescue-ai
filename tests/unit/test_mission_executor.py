"""Unit tests for MissionExecutor pickup and delivery flows."""

from field_robot.communication import InProcessDispatcherAdapter, InProcessSwapAdapter
from field_robot.mission_executor import MissionExecutor
from shared.enums import MissionStatus, RobotStatus
from shared.models import Mission, Robot


def test_pickup_requires_valid_confirmation() -> None:
    dispatcher = InProcessDispatcherAdapter()
    swap = InProcessSwapAdapter(
        lambda req: {
            "mission_id": req["mission_id"],
            "robot_id": req["robot_id"],
            "reservation_id": req["reservation_id"],
            "battery_id": req["battery_id"],
            "success": False,
            "reason": "RESERVATION_INVALID",
        }
    )
    executor = MissionExecutor(dispatcher, swap, credential_ref="SECRET-CRED-123")
    robot = Robot(robot_id="R01", position="S01", status=RobotStatus.WAITING_FOR_PICKUP)
    mission = Mission(
        mission_id="M001",
        order_id="O001",
        robot_id="R01",
        station_id="S01",
        customer_node="N20",
        battery_id="B001",
        reservation_id="RSV-001",
        route=["S01", "N20"],
    )

    ok, reason = executor.execute_pickup(robot, mission)
    assert ok is False
    assert reason == "RESERVATION_INVALID"
    assert robot.carried_battery_id is None
    assert robot.status == RobotStatus.WAITING_FOR_PICKUP
    # Credential ref must not be stored in adapter request log
    assert "credential_ref" not in swap.requests[0]


def test_pickup_and_idempotent_delivery_confirmation() -> None:
    dispatcher = InProcessDispatcherAdapter()
    swap = InProcessSwapAdapter(
        lambda req: {
            "mission_id": req["mission_id"],
            "robot_id": req["robot_id"],
            "reservation_id": req["reservation_id"],
            "battery_id": "B001",
            "success": True,
            "reason": None,
        }
    )
    executor = MissionExecutor(dispatcher, swap)
    robot = Robot(robot_id="R01", position="S01", status=RobotStatus.WAITING_FOR_PICKUP)
    mission = Mission(
        mission_id="M001",
        order_id="O001",
        robot_id="R01",
        station_id="S01",
        customer_node="N20",
        battery_id="B001",
        reservation_id="RSV-001",
        route=["S01", "N20"],
    )

    ok, _ = executor.execute_pickup(robot, mission)
    assert ok is True
    assert robot.carried_battery_id == "B001"
    assert robot.status == RobotStatus.MOVING_TO_CUSTOMER

    robot.position = "N20"
    ok_del, _ = executor.execute_delivery(robot, mission)
    assert ok_del is True
    assert robot.status == RobotStatus.COMPLETED
    assert robot.carried_battery_id is None
    assert mission.status == MissionStatus.COMPLETED
    assert len(dispatcher.deliveries) == 1
    assert dispatcher.deliveries[0]["battery_id"] == "B001"
