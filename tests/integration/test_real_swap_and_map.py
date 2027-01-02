"""End-to-end integration test: FieldRobotAgent + RealSwapStationBridge + SwapStationAgent + map_data.json."""

from core.swap_station import ReservationStatus, SlotStatus
from shared.enums import RobotStatus
from simulation.web_runtime import WebSimulationRuntime


def test_real_swap_station_and_field_robot_on_map() -> None:
    rt = WebSimulationRuntime("core/map_data.json")

    start_res = rt.start_mission(robot_id="ROBOT_1", depot_index=1, partner_flow=True)
    assignment = start_res["assignment"]
    assert assignment["accepted"] is True

    r1 = rt.manager.get("ROBOT_1")
    mission = r1.current_mission
    assert mission is not None
    res_id = mission.reservation_id
    comp_id = mission.compartment_id
    assert res_id and comp_id

    # Compartment should be RESERVED_LOCKED after CSP reservation (Step K)
    station = rt.swap_agent.inventory.get_station("BATTERY_DEPOT_2")
    assert station.compartments[comp_id].status == SlotStatus.RESERVED_LOCKED

    saw_empty_after_pickup = False
    for _ in range(30):
        rt.step()
        if station.compartments[comp_id].status == SlotStatus.EMPTY:
            saw_empty_after_pickup = True
        if r1.robot.status == RobotStatus.COMPLETED:
            break

    assert saw_empty_after_pickup is True
    assert r1.robot.status == RobotStatus.COMPLETED
    assert r1.robot.carried_battery_id is None
    assert station.compartments[comp_id].status == SlotStatus.CHARGING
    assert rt.swap_agent._reservations[res_id].status == ReservationStatus.COMPLETED
