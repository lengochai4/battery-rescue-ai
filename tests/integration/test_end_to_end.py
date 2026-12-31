"""Integration tests covering acceptance scenarios A, B, C and INT-01..INT-10."""

from field_robot import (
    EnvironmentMonitor,
    FieldRobotAgent,
    InProcessDispatcherAdapter,
    InProcessSwapAdapter,
    Navigator,
    RobotManager,
)
from shared.enums import RobotStatus
from shared.messages import MissionAssignment
from shared.models import Robot
from simulation.city_map import CITY_GRAPH, find_shortest_path
from simulation.mock_dispatcher import MockDispatcher
from simulation.mock_swap_station import MockSwapStation


def _setup_system():
    env = EnvironmentMonitor(CITY_GRAPH)
    manager = RobotManager()
    dispatcher = MockDispatcher(CITY_GRAPH, robot_manager=manager)
    swap = MockSwapStation(valid_reservations={"RSV-001": "B001", "RSV-002": "B002"})
    disp_port = InProcessDispatcherAdapter(
        on_incident=dispatcher.handle_incident,
        on_status=dispatcher.handle_status,
        on_delivery=dispatcher.handle_delivery,
        on_failure=dispatcher.handle_failure,
    )
    swap_port = InProcessSwapAdapter(handler=swap.handle_pickup_request)

    for rid, pos in (("R01", "N01"), ("R02", "N04")):
        agent = FieldRobotAgent(
            robot=Robot(robot_id=rid, position=pos, energy_level=100.0),
            dispatcher_port=disp_port,
            swap_port=swap_port,
            navigator=Navigator(CITY_GRAPH, energy_cost_per_distance=0.5),
            env_monitor=env,
        )
        manager.register(agent)

    return env, manager, dispatcher, swap


def test_acceptance_scenario_a_normal_delivery() -> None:
    """INT-01, INT-03, INT-07: Normal end-to-end delivery from N01 -> S01 -> N20."""
    _, manager, dispatcher, _ = _setup_system()
    r1 = find_shortest_path(CITY_GRAPH, "N01", "S01")
    r2 = find_shortest_path(CITY_GRAPH, "S01", "N20")
    assert r1 and r2

    mission = MissionAssignment(
        mission_id="M001",
        order_id="O001",
        robot_id="R01",
        station_id="S01",
        customer_node="N20",
        battery_id="B001",
        reservation_id="RSV-001",
        route=r1 + r2[1:],
        route_version=1,
    )
    dispatcher.register_mission_targets("M001", "S01", "N20")
    assert manager.assign_mission(mission)["accepted"] is True

    for _ in range(25):
        manager.tick_all()
        if manager.get("R01").robot.status == RobotStatus.COMPLETED:
            break

    r01 = manager.get("R01").robot
    assert r01.status == RobotStatus.COMPLETED
    assert r01.position == "N20"
    assert len(dispatcher.deliveries) == 1
    assert dispatcher.deliveries[0]["mission_id"] == "M001"


def test_acceptance_scenario_b_road_blocked_reroute() -> None:
    """INT-04, INT-05, INT-09: Blocked edge triggers IncidentReport and RouteUpdate v2."""
    env, manager, dispatcher, _ = _setup_system()
    r1 = find_shortest_path(CITY_GRAPH, "N01", "S01")
    r2 = find_shortest_path(CITY_GRAPH, "S01", "N20")
    assert r1 and r2
    full_route = r1 + r2[1:]

    mission = MissionAssignment(
        mission_id="M001",
        order_id="O001",
        robot_id="R01",
        station_id="S01",
        customer_node="N20",
        battery_id="B001",
        reservation_id="RSV-001",
        route=full_route,
        route_version=1,
    )
    dispatcher.register_mission_targets("M001", "S01", "N20")
    manager.assign_mission(mission)

    # Block edge (N10, N15) after station pickup
    env.set_road_blocked("N10", "N15", "Construction")

    for _ in range(30):
        manager.tick_all()
        if manager.get("R01").robot.status == RobotStatus.COMPLETED:
            break

    r01 = manager.get("R01").robot
    assert r01.status == RobotStatus.COMPLETED
    assert r01.route_version >= 2
    assert len(dispatcher.incidents) == 1
    assert dispatcher.incidents[0]["blocked_edge"] == ["N10", "N15"]


def test_acceptance_scenario_c_robot_failure_and_handover() -> None:
    """INT-08, INT-10: R01 fails carrying B001; R02 takes handover mission."""
    _, manager, dispatcher, _ = _setup_system()
    r1 = find_shortest_path(CITY_GRAPH, "N01", "S01")
    assert r1

    m1 = MissionAssignment(
        mission_id="M001",
        order_id="O001",
        robot_id="R01",
        station_id="S01",
        customer_node="N20",
        battery_id="B001",
        reservation_id="RSV-001",
        route=r1,
        route_version=1,
    )
    manager.assign_mission(m1)
    for _ in range(10):
        manager.tick_all()
        if manager.get("R01").robot.carried_battery_id == "B001":
            break

    failure = manager.get("R01").trigger_failure("MOTOR_FAILURE")
    assert failure["carried_battery_id"] == "B001"
    assert manager.get("R01").robot.status == RobotStatus.FAILED
    assert len(dispatcher.failures) == 1

    # Handover to R02
    r2_to_s01 = find_shortest_path(CITY_GRAPH, "N04", "S01")
    s01_to_n20 = find_shortest_path(CITY_GRAPH, "S01", "N20")
    assert r2_to_s01 and s01_to_n20
    m2 = MissionAssignment(
        mission_id="M001-HANDOVER",
        order_id="O001",
        robot_id="R02",
        station_id="S01",
        customer_node="N20",
        battery_id="B002",
        reservation_id="RSV-002",
        route=r2_to_s01 + s01_to_n20[1:],
        route_version=1,
    )
    assert manager.assign_mission(m2)["accepted"] is True
    for _ in range(25):
        manager.tick_all()
        if manager.get("R02").robot.status == RobotStatus.COMPLETED:
            break

    assert manager.get("R02").robot.status == RobotStatus.COMPLETED
    assert len(dispatcher.deliveries) == 1
