"""Unit tests for FieldRobotAgent mission validation, route updates, and state transitions."""

import pytest

from field_robot.communication import InProcessDispatcherAdapter, InProcessSwapAdapter
from field_robot.environment_monitor import EnvironmentMonitor
from field_robot.mission_executor import InvalidStateTransitionError, transition_state
from field_robot.navigation import Navigator
from field_robot.robot_agent import FieldRobotAgent
from shared.enums import ErrorCode, RobotStatus
from shared.models import Robot

GRAPH = {
    "N01": {"N04": 2.0},
    "N04": {"N01": 2.0, "S01": 2.0, "N08": 2.0},
    "S01": {"N04": 2.0, "N20": 3.0},
    "N08": {"N04": 2.0, "N20": 2.0},
    "N20": {"S01": 3.0, "N08": 2.0},
}


def _make_agent(robot_id: str = "R01", position: str = "N01") -> FieldRobotAgent:
    dispatcher = InProcessDispatcherAdapter()
    swap = InProcessSwapAdapter(lambda req: {"success": True, **req})
    env = EnvironmentMonitor(GRAPH)
    nav = Navigator(GRAPH)
    robot = Robot(robot_id=robot_id, position=position)
    return FieldRobotAgent(robot, dispatcher, swap, nav, env)


def _valid_mission(robot_id: str = "R01") -> dict:
    return {
        "message_id": "MSG-1001",
        "mission_id": "M001",
        "order_id": "O001",
        "robot_id": robot_id,
        "station_id": "S01",
        "customer_node": "N20",
        "battery_id": "B001",
        "route": ["N01", "N04", "S01", "N20"],
        "route_version": 1,
    }


def test_accept_valid_mission() -> None:
    agent = _make_agent()
    res = agent.assign_mission(_valid_mission())
    assert res["accepted"] is True
    assert agent.robot.status == RobotStatus.ASSIGNED
    assert agent.robot.current_mission_id == "M001"


def test_reject_wrong_robot_id() -> None:
    agent = _make_agent(robot_id="R01")
    res = agent.assign_mission(_valid_mission(robot_id="R02"))
    assert res["accepted"] is False
    assert res["reason"] == ErrorCode.WRONG_ROBOT.value
    assert agent.robot.status == RobotStatus.IDLE


def test_reject_when_robot_busy() -> None:
    agent = _make_agent()
    agent.assign_mission(_valid_mission())
    second = _valid_mission()
    second["message_id"] = "MSG-1002"
    second["mission_id"] = "M002"
    res = agent.assign_mission(second)
    assert res["accepted"] is False
    assert res["reason"] == ErrorCode.ROBOT_BUSY.value


def test_reject_missing_required_field() -> None:
    agent = _make_agent()
    bad = _valid_mission()
    del bad["station_id"]
    res = agent.assign_mission(bad)
    assert res["accepted"] is False
    assert ErrorCode.INVALID_MISSION.value in res["reason"]


def test_reject_stale_route_version_and_accept_higher_version() -> None:
    agent = _make_agent()
    agent.assign_mission(_valid_mission())

    stale = {
        "mission_id": "M001",
        "robot_id": "R01",
        "route": ["N01", "N04", "S01"],
        "route_version": 1,
    }
    res_stale = agent.receive_route_update(stale)
    assert res_stale["reason"] == ErrorCode.STALE_ROUTE_VERSION.value

    newer = {
        "mission_id": "M001",
        "robot_id": "R01",
        "route": ["N01", "N04", "N08", "N20"],
        "route_version": 2,
    }
    res_new = agent.receive_route_update(newer)
    assert res_new["accepted"] is True
    assert agent.robot.route_version == 2


def test_illegal_state_transition_raises() -> None:
    robot = Robot(robot_id="R01", position="N01", status=RobotStatus.FAILED)
    with pytest.raises(InvalidStateTransitionError):
        transition_state(robot, RobotStatus.MOVING_TO_CUSTOMER)
