"""End-to-end demo for Field Robot Agent simulation."""

from __future__ import annotations

import argparse
import logging
import webbrowser
from pathlib import Path

from config.settings import load_settings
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
from simulation.event_scheduler import EventScheduler
from simulation.mock_dispatcher import MockDispatcher
from simulation.mock_swap_station import MockSwapStation
from simulation.visualizer import SimulationRecorder


def run_demo(
    export_map: bool = False,
    open_browser: bool = False,
    partner_flow: bool = False,
) -> Path | None:
    """Run multi-robot demo covering normal delivery, road block detour, and failure handover."""
    settings = load_settings()
    logging.basicConfig(
        level=getattr(logging, settings.log_level.upper(), logging.INFO),
        format="%(asctime)s [%(levelname)s] %(name)s: %(message)s",
    )

    env_monitor = EnvironmentMonitor(
        graph=CITY_GRAPH,
        default_traffic_factor=settings.environment.traffic_factor_default,
        allow_road_block=settings.environment.allow_road_block_events,
        allow_accident=settings.environment.allow_accident_events,
        allow_traffic_jam=settings.environment.allow_traffic_jam_events,
    )
    manager = RobotManager()
    dispatcher = MockDispatcher(CITY_GRAPH, robot_manager=manager)
    swap = MockSwapStation(valid_reservations={"RSV-001": "B001", "RSV-002": "B002"})

    dispatcher_port = InProcessDispatcherAdapter(
        on_incident=dispatcher.handle_incident,
        on_status=dispatcher.handle_status,
        on_delivery=dispatcher.handle_delivery,
        on_failure=dispatcher.handle_failure,
    )
    swap_port = InProcessSwapAdapter(
        handler=swap.handle_pickup_request,
        return_handler=swap.handle_battery_return,
        retry_count=settings.communication.retry_count,
        retry_delay_seconds=0.0,
    )

    for rid, start_pos in (("R01", "N01"), ("R02", "N04")):
        robot = Robot(
            robot_id=rid,
            position=start_pos,
            energy_level=settings.robot.default_energy,
        )
        navigator = Navigator(
            graph=CITY_GRAPH,
            energy_cost_per_distance=settings.robot.movement_energy_cost_per_distance,
            low_energy_threshold=settings.robot.low_energy_threshold,
        )
        agent = FieldRobotAgent(
            robot=robot,
            dispatcher_port=dispatcher_port,
            swap_port=swap_port,
            navigator=navigator,
            env_monitor=env_monitor,
            credential_ref=settings.test_pickup_credential_ref,
        )
        manager.register(agent)

    # Scenario: R01 delivers B001 from S01 to N20; edge (N10, N15) gets blocked at tick 4
    route_r01 = find_shortest_path(CITY_GRAPH, "N01", "S01")
    assert route_r01 is not None
    to_customer = find_shortest_path(CITY_GRAPH, "S01", "N20")
    assert to_customer is not None
    full_route = route_r01 + to_customer[1:]

    mission = MissionAssignment(
        mission_id="M001",
        order_id="O001",
        robot_id="R01",
        station_id="S01",
        customer_node="N20",
        battery_id="B001",
        reservation_id="RSV-001",
        compartment_id="S01_SLOT_1",
        require_battery_return=partner_flow,
        return_route=list(reversed(to_customer)) if partner_flow else [],
        route=full_route,
        route_version=1,
    )
    dispatcher.register_mission_targets("M001", "S01", "N20")
    accept_res = manager.assign_mission(mission)
    print(f"Mission M001 assigned to R01: {accept_res}")

    scheduler = EventScheduler()
    scheduler.schedule(
        tick=4,
        description="Road blocked on (N10, N15)",
        action=lambda em: em.set_road_blocked("N10", "N15", "Construction block"),
    )

    recorder = SimulationRecorder(CITY_GRAPH) if export_map else None

    for tick in range(1, settings.simulation.max_steps + 1):
        events = scheduler.run_tick(tick, env_monitor)
        for ev in events:
            print(f"[Tick {tick}] Event: {ev}")
        statuses = manager.tick_all()
        r01 = manager.get("R01").robot
        print(
            f"[Tick {tick}] R01 pos={r01.position} status={r01.status.value} "
            f"energy={r01.energy_level:.1f} route_v={r01.route_version} "
            f"battery={r01.carried_battery_id}"
        )
        if recorder is not None:
            recorder.record_tick(
                tick=tick,
                manager=manager,
                env_monitor=env_monitor,
                events=events,
                incidents_count=len(dispatcher.incidents),
                deliveries_count=len(dispatcher.deliveries),
                failures_count=len(dispatcher.failures),
            )
        if statuses["R01"] == RobotStatus.COMPLETED:
            break

    print(f"Incidents reported: {len(dispatcher.incidents)}")
    print(f"Deliveries confirmed: {len(dispatcher.deliveries)}")

    # Scenario 2: R02 simulates failure while carrying B002
    r02_route = find_shortest_path(CITY_GRAPH, "N04", "S01")
    assert r02_route is not None
    m2 = MissionAssignment(
        mission_id="M002",
        order_id="O002",
        robot_id="R02",
        station_id="S01",
        customer_node="N20",
        battery_id="B002",
        reservation_id="RSV-002",
        route=r02_route,
        route_version=1,
    )
    manager.assign_mission(m2)
    for _ in range(5):
        manager.tick_all()
        if manager.get("R02").robot.carried_battery_id == "B002":
            break
    failure_msg = manager.get("R02").trigger_failure("MOTOR_FAILURE")
    print(f"R02 Failure reported: {failure_msg}")

    if recorder is not None:
        recorder.record_tick(
            tick=len(recorder.snapshots) + 1,
            manager=manager,
            env_monitor=env_monitor,
            events=["R02 MOTOR_FAILURE reported"],
            incidents_count=len(dispatcher.incidents),
            deliveries_count=len(dispatcher.deliveries),
            failures_count=len(dispatcher.failures),
        )
        out_path = recorder.export_html(Path("logs") / "simulation_map.html")
        print(f"2D Map visualization exported to: {out_path.resolve()}")
        if open_browser:
            webbrowser.open(out_path.resolve().as_uri())
        return out_path
    return None


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Field Robot Agent simulation demo")
    parser.add_argument("--visualize", action="store_true", help="Export 2D HTML map visualization")
    parser.add_argument("--open", action="store_true", help="Open exported HTML map in default browser")
    parser.add_argument(
        "--partner-flow",
        action="store_true",
        help="Run Swap Station partner return flow (pickup full -> deliver -> return depleted battery)",
    )
    args = parser.parse_args()
    run_demo(
        export_map=args.visualize or args.open,
        open_browser=args.open,
        partner_flow=args.partner_flow,
    )
