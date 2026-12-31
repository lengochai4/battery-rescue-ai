"""Unit tests for EnvironmentMonitor and IncidentHandler."""

from field_robot.communication import InProcessDispatcherAdapter
from field_robot.environment_monitor import EnvironmentMonitor
from field_robot.incident_handler import IncidentHandler
from shared.enums import EdgeState, IncidentType, Severity
from shared.models import Robot

GRAPH = {
    "N08": {"N09": 2.0, "N12": 3.0},
    "N09": {"N08": 2.0},
    "N12": {"N08": 3.0},
}


def test_environment_detects_road_block_traffic_jam_and_accident() -> None:
    env = EnvironmentMonitor(GRAPH)

    env.set_road_blocked("N08", "N09")
    assert env.check_edge("N08", "N09").state == EdgeState.BLOCKED
    assert env.is_edge_passable("N08", "N09") is False

    env.clear_edge("N08", "N09")
    assert env.is_edge_passable("N08", "N09") is True

    env.set_traffic_jam("N08", "N12", traffic_factor=2.5)
    jam_status = env.check_edge("N08", "N12")
    assert jam_status.state == EdgeState.OPEN
    assert jam_status.traffic_factor == 2.5
    assert jam_status.incident_type == IncidentType.TRAFFIC_JAM

    env.set_accident("N08", "N09", blocking=True)
    acc_status = env.check_edge("N08", "N09")
    assert acc_status.state == EdgeState.BLOCKED
    assert acc_status.incident_type == IncidentType.ACCIDENT


def test_incident_handler_deduplicates_same_incident() -> None:
    dispatcher = InProcessDispatcherAdapter()
    handler = IncidentHandler(dispatcher)
    robot = Robot(
        robot_id="R01",
        position="N08",
        route_version=1,
        carried_battery_id="B001",
    )

    first = handler.report_incident(
        robot=robot,
        mission_id="M001",
        incident_type=IncidentType.ROAD_BLOCKED,
        severity=Severity.HIGH,
        blocked_edge=("N08", "N09"),
    )
    second = handler.report_incident(
        robot=robot,
        mission_id="M001",
        incident_type=IncidentType.ROAD_BLOCKED,
        severity=Severity.HIGH,
        blocked_edge=("N08", "N09"),
    )

    assert first is not None
    assert second is None
    assert len(dispatcher.incidents) == 1
    sent = dispatcher.incidents[0]
    assert sent["robot_id"] == "R01"
    assert sent["mission_id"] == "M001"
    assert sent["current_node"] == "N08"
    assert sent["blocked_edge"] == ["N08", "N09"]
    assert sent["carried_battery_id"] == "B001"
    assert sent["route_version"] == 1
