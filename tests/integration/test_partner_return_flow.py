"""Integration tests for Swap Station partner depleted-battery return flow (A->U + R1->R4)."""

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


def test_partner_flow_pickup_deliver_and_return_depleted_battery() -> None:
    env = EnvironmentMonitor(CITY_GRAPH)
    manager = RobotManager()
    dispatcher = MockDispatcher(CITY_GRAPH, robot_manager=manager)
    swap = MockSwapStation(valid_reservations={"RSV-001": "B001"})

    disp_port = InProcessDispatcherAdapter(
        on_incident=dispatcher.handle_incident,
        on_status=dispatcher.handle_status,
        on_delivery=dispatcher.handle_delivery,
        on_failure=dispatcher.handle_failure,
    )
    swap_port = InProcessSwapAdapter(
        handler=swap.handle_pickup_request,
        return_handler=swap.handle_battery_return,
    )
    agent = FieldRobotAgent(
        robot=Robot(robot_id="R01", position="N01", energy_level=100.0),
        dispatcher_port=disp_port,
        swap_port=swap_port,
        navigator=Navigator(CITY_GRAPH, energy_cost_per_distance=0.5),
        env_monitor=env,
    )
    manager.register(agent)

    to_station = find_shortest_path(CITY_GRAPH, "N01", "S01")
    to_customer = find_shortest_path(CITY_GRAPH, "S01", "N20")
    assert to_station and to_customer

    mission = MissionAssignment(
        mission_id="M001",
        order_id="O001",
        robot_id="R01",
        station_id="S01",
        customer_node="N20",
        battery_id="B001",
        reservation_id="RSV-001",
        compartment_id="S01_SLOT_1",
        require_battery_return=True,
        return_route=list(reversed(to_customer)),
        route=to_station + to_customer[1:],
        route_version=1,
    )
    dispatcher.register_mission_targets("M001", "S01", "N20")
    assert manager.assign_mission(mission)["accepted"] is True

    # Block (N10, N15) so return leg also triggers detour if needed
    env.set_road_blocked("N10", "N15", "Construction")

    saw_returning_state = False
    for _ in range(35):
        manager.tick_all()
        if agent.robot.status == RobotStatus.RETURNING_TO_STATION:
            saw_returning_state = True
        if agent.robot.status == RobotStatus.COMPLETED:
            break

    assert saw_returning_state is True
    assert agent.robot.status == RobotStatus.COMPLETED
    assert agent.robot.position == "S01"
    assert agent.robot.carried_battery_id is None
    assert len(dispatcher.deliveries) == 1
    assert len(swap.returned_batteries) == 1
    assert swap.returned_batteries[0]["depleted_battery_id"] == "DEPLETED-B001"
    assert swap.returned_batteries[0]["compartment_id"] == "S01_SLOT_1"
    assert "RSV-001" not in swap.awaiting_return
