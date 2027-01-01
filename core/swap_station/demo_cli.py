"""CLI demonstration exercising all branches of the Swap Station Agent flowchart (A -> U)."""

from __future__ import annotations

import sys
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parents[2]
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from core.swap_station import (  # noqa: E402
    Battery,
    BatteryRequest,
    BatteryReturnRequest,
    BatteryType,
    PickupRequest,
    SwapStationAgent,
)


def _print_trace(title: str, trace: list) -> None:
    print(f"\n=== {title} ===")
    for step in trace:
        print(f"  [{step.node:2s}] {step.label:<32s} | {step.detail}")


def main() -> None:
    agent = SwapStationAgent.from_map_json()

    # Scenario 1: Happy path (A -> M -> N -> U -> R1..R4 depleted battery return)
    res1 = agent.handle_battery_request(
        BatteryRequest(
            request_id="DEMO-01",
            robot_id="ROBOT_1",
            battery_type=BatteryType.LFP_48V,
            min_soc=85.0,
            preferred_stations=["BATTERY_DEPOT_2"],
        )
    )
    _print_trace("Scenario 1a: Reserve at BATTERY_DEPOT_2 (CSP filters 51C overheated pack!)", res1.flow_trace)
    for ev in res1.csp_trace:
        status = "PASS" if ev.passed else f"FAIL {ev.violated_constraints}"
        print(f"    CSP {ev.compartment_id} ({ev.battery_id}): {status}")

    assert res1.ok and res1.ticket is not None
    pickup1 = agent.handle_robot_pickup(
        PickupRequest(
            reservation_id=res1.ticket.reservation_id,
            station_id=res1.ticket.station_id,
            robot_id="ROBOT_1",
            pin_code=res1.ticket.pickup_pin,
        )
    )
    _print_trace("Scenario 1b: Robot pickup -> Slot closed as EMPTY awaiting return", pickup1.flow_trace)

    ret1 = agent.handle_depleted_battery_return(
        BatteryReturnRequest(
            reservation_id=res1.ticket.reservation_id,
            station_id=res1.ticket.station_id,
            robot_id="ROBOT_1",
            compartment_id=res1.ticket.compartment_id,
            depleted_battery=Battery("CUST-DEPLETED-01", BatteryType.LFP_48V, 4.0, 88.0, 34.0, 145),
        )
    )
    _print_trace("Scenario 1c: Robot returns customer's depleted battery -> CHARGING", ret1.flow_trace)

    # Scenario 2: Fallback when preferred station BATTERY_DEPOT_5 has 0 AVAILABLE batteries
    res2 = agent.handle_battery_request(
        BatteryRequest(
            request_id="DEMO-02",
            robot_id="ROBOT_2",
            battery_type=BatteryType.NMC_60V,
            min_soc=90.0,
            preferred_stations=["BATTERY_DEPOT_5", "BATTERY_DEPOT_4", "BATTERY_DEPOT_6"],
        )
    )
    _print_trace("Scenario 2: Fallback BATTERY_DEPOT_5 (no avail) -> DEPOT_4 (SOH fail) -> DEPOT_6 (pass)", res2.flow_trace)

    # Scenario 3: Wrong PIN rejection (P=No -> Q)
    assert res2.ok and res2.ticket is not None
    bad_pickup = agent.handle_robot_pickup(
        PickupRequest(
            reservation_id=res2.ticket.reservation_id,
            station_id=res2.ticket.station_id,
            robot_id="ROBOT_2",
            pin_code="000000" if res2.ticket.pickup_pin != "000000" else "999999",
        )
    )
    _print_trace("Scenario 3: Wrong PIN rejection (P=No -> Q)", bad_pickup.flow_trace)

    # Scenario 4: All stations unavailable (F=No -> G)
    res4 = agent.handle_battery_request(
        BatteryRequest(
            request_id="DEMO-04",
            robot_id="ROBOT_5",
            battery_type=BatteryType.NMC_72V,
            min_soc=99.5,  # Impossible threshold across all 7 stations
        )
    )
    _print_trace("Scenario 4: Impossible constraint across all 7 stations -> G (Return Unavailable)", res4.flow_trace)


if __name__ == "__main__":
    main()
