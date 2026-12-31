"""Unit tests for graph navigation and energy tracking."""

from field_robot.environment_monitor import EnvironmentMonitor
from field_robot.navigation import Navigator
from shared.enums import ErrorCode, IncidentType
from shared.models import Robot

SAMPLE_GRAPH = {
    "N01": {"N02": 2.0, "N03": 4.0},
    "N02": {"N01": 2.0, "N04": 3.0},
    "N03": {"N01": 4.0, "N04": 1.5},
    "N04": {"N02": 3.0, "N03": 1.5, "N05": 2.0},
    "N05": {"N04": 2.0},
}


def test_validate_valid_route() -> None:
    nav = Navigator(SAMPLE_GRAPH)
    ok, err = nav.validate_route(["N01", "N02", "N04", "N05"], start_node="N01")
    assert ok is True
    assert err is None


def test_reject_route_with_unknown_node() -> None:
    nav = Navigator(SAMPLE_GRAPH)
    ok, err = nav.validate_route(["N01", "N99"])
    assert ok is False
    assert "Unknown node" in (err or "")


def test_reject_route_with_missing_edge() -> None:
    nav = Navigator(SAMPLE_GRAPH)
    ok, err = nav.validate_route(["N01", "N05"])
    assert ok is False
    assert "No edge" in (err or "")


def test_step_updates_position_and_energy() -> None:
    env = EnvironmentMonitor(SAMPLE_GRAPH)
    nav = Navigator(SAMPLE_GRAPH, energy_cost_per_distance=0.5, low_energy_threshold=20.0)
    robot = Robot(robot_id="R01", position="N01", energy_level=100.0)
    nav.set_route(["N01", "N02", "N04"], robot=robot)

    res1 = nav.step(robot, env)
    assert res1.moved is True
    assert res1.arrived is False
    assert robot.position == "N02"
    assert robot.energy_level == 99.0

    res2 = nav.step(robot, env)
    assert res2.moved is True
    assert res2.arrived is True
    assert robot.position == "N04"
    assert robot.energy_level == 97.5


def test_blocked_edge_stops_robot_safely() -> None:
    env = EnvironmentMonitor(SAMPLE_GRAPH)
    env.set_road_blocked("N02", "N04")
    nav = Navigator(SAMPLE_GRAPH, energy_cost_per_distance=0.5)
    robot = Robot(robot_id="R01", position="N01", energy_level=100.0)
    nav.set_route(["N01", "N02", "N04"], robot=robot)

    res1 = nav.step(robot, env)
    assert res1.moved is True
    assert robot.position == "N02"

    res2 = nav.step(robot, env)
    assert res2.moved is False
    assert res2.blocked is True
    assert res2.incident_type == IncidentType.ROAD_BLOCKED
    assert res2.edge == ("N02", "N04")
    assert robot.position == "N02"


def test_insufficient_energy_prevents_movement() -> None:
    env = EnvironmentMonitor(SAMPLE_GRAPH)
    nav = Navigator(SAMPLE_GRAPH, energy_cost_per_distance=5.0)
    robot = Robot(robot_id="R01", position="N01", energy_level=2.0)
    nav.set_route(["N01", "N02"], robot=robot)

    res = nav.step(robot, env)
    assert res.moved is False
    assert res.insufficient_energy is True
    assert res.error_code == ErrorCode.INSUFFICIENT_ENERGY
    assert robot.position == "N01"
