"""Comprehensive unit tests for Swap Station Agent (covering all Flowchart A -> U + R1..R4 paths)."""

from __future__ import annotations

import sys
import unittest
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parent.parent
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from core.swap_station import (  # noqa: E402
    Battery,
    BatteryRequest,
    BatteryReturnRequest,
    BatteryType,
    Compartment,
    PickupRequest,
    ReservationStatus,
    SlotStatus,
    StationInventory,
    SwapErrorCode,
    SwapStation,
    SwapStationAgent,
)


class FakeClock:
    def __init__(self, initial: float = 1_000_000.0) -> None:
        self.now = initial

    def __call__(self) -> float:
        return self.now

    def advance(self, seconds: float) -> None:
        self.now += seconds


class TestSwapStationAgent(unittest.TestCase):
    def setUp(self) -> None:
        self.clock = FakeClock()
        self.agent = SwapStationAgent.from_map_json(clock=self.clock)

    def test_T01_happy_path_full_flowchart_A_to_U(self) -> None:
        """T01: Full A->B->C->D(Yes)->H->I->J->K->L->M->N->O->P(Yes)->R->S->T->U."""
        req = BatteryRequest(
            request_id="REQ-T01",
            robot_id="ROBOT_1",
            battery_type=BatteryType.LFP_48V,
            min_soc=85.0,
            preferred_stations=["BATTERY_DEPOT_2"],
        )
        res = self.agent.handle_battery_request(req)
        self.assertTrue(res.ok)
        self.assertIsNotNone(res.ticket)
        assert res.ticket is not None

        # BATTERY_DEPOT_2 has BAT-D2-03 (99% SoC but 51C overheated) and BAT-D2-01 (92% SoC, 32C)
        # CSP must reject overheated BAT-D2-03 and select BAT-D2-01!
        self.assertEqual(res.ticket.station_id, "BATTERY_DEPOT_2")
        self.assertEqual(res.ticket.battery_id, "BAT-D2-01")
        self.assertEqual(res.ticket.access_node, "N_36_8")
        self.assertEqual(len(res.ticket.pickup_pin), 6)
        self.assertTrue(res.ticket.pickup_pin.isdigit())

        # Verify exact flowchart nodes visited in Phase 1-3
        nodes_phase1 = [s.node for s in res.flow_trace]
        self.assertEqual(nodes_phase1, ["A", "B", "C", "D", "H", "I", "J", "K", "L", "M"])

        # Compartment must be RESERVED_LOCKED
        slot = self.agent.inventory.get_compartment(
            res.ticket.station_id, res.ticket.compartment_id
        )
        self.assertEqual(slot.status, SlotStatus.RESERVED_LOCKED)
        self.assertEqual(slot.locked_by_reservation_id, res.ticket.reservation_id)

        # Phase 4: Robot arrives and verifies PIN + Robot ID
        pickup = self.agent.handle_robot_pickup(
            PickupRequest(
                reservation_id=res.ticket.reservation_id,
                station_id=res.ticket.station_id,
                robot_id="ROBOT_1",
                pin_code=res.ticket.pickup_pin,
            )
        )
        self.assertTrue(pickup.ok)
        self.assertIsNotNone(pickup.battery)
        assert pickup.battery is not None
        self.assertEqual(pickup.battery.battery_id, "BAT-D2-01")
        self.assertEqual(pickup.slot_status_after, SlotStatus.EMPTY)

        nodes_phase4 = [s.node for s in pickup.flow_trace]
        self.assertEqual(nodes_phase4, ["N", "O", "P", "R", "S", "T", "U"])

        # VinFast-style partner agreement: slot is EMPTY and bound to ROBOT_1's reservation
        self.assertEqual(slot.status, SlotStatus.EMPTY)
        self.assertIsNone(slot.battery)
        self.assertEqual(slot.expected_return_reservation_id, res.ticket.reservation_id)
        self.assertEqual(slot.expected_return_robot_id, "ROBOT_1")

        # Reservation moves to AWAITING_RETURN
        internal_res = self.agent.get_reservation(res.ticket.reservation_id)
        assert internal_res is not None
        self.assertEqual(internal_res.status, ReservationStatus.AWAITING_RETURN)

    def test_T02_fallback_when_preferred_station_has_zero_available_batteries(self) -> None:
        """T02: D(No) -> E -> F(Yes) -> C when BATTERY_DEPOT_5 has 0 AVAILABLE slots."""
        req = BatteryRequest(
            request_id="REQ-T02",
            robot_id="ROBOT_2",
            battery_type=BatteryType.NMC_60V,
            min_soc=90.0,
            preferred_stations=["BATTERY_DEPOT_5", "BATTERY_DEPOT_6"],
        )
        res = self.agent.handle_battery_request(req)
        self.assertTrue(res.ok)
        assert res.ticket is not None
        self.assertEqual(res.checked_stations, ["BATTERY_DEPOT_5", "BATTERY_DEPOT_6"])
        self.assertEqual(res.ticket.station_id, "BATTERY_DEPOT_6")
        self.assertEqual(res.ticket.battery_id, "BAT-D6-02")

        nodes = [s.node for s in res.flow_trace]
        self.assertEqual(
            nodes,
            ["A", "B", "C", "D", "E", "F", "C", "D", "H", "I", "J", "K", "L", "M"],
        )

    def test_T03_fallback_when_station_available_but_fails_CSP(self) -> None:
        """T03: D(Yes) -> H(Fail SOH<80%) -> E -> F(Yes) -> C -> H(Pass)."""
        # BATTERY_DEPOT_4 has NMC_60V BAT-D4-02 with SoH=71% (violates C4_MIN_SOH >= 80%)
        req = BatteryRequest(
            request_id="REQ-T03",
            robot_id="ROBOT_4",
            battery_type=BatteryType.NMC_60V,
            min_soc=90.0,
            min_soh=80.0,
            preferred_stations=["BATTERY_DEPOT_4", "BATTERY_DEPOT_6"],
        )
        res = self.agent.handle_battery_request(req)
        self.assertTrue(res.ok)
        assert res.ticket is not None
        self.assertEqual(res.checked_stations, ["BATTERY_DEPOT_4", "BATTERY_DEPOT_6"])
        self.assertEqual(res.ticket.station_id, "BATTERY_DEPOT_6")

        # Confirm CSP recorded C4_MIN_SOH violation on BAT-D4-02
        d4_eval = [e for e in res.csp_trace if e.battery_id == "BAT-D4-02"][0]
        self.assertFalse(d4_eval.passed)
        self.assertTrue(any("C4_MIN_SOH" in v for v in d4_eval.violated_constraints))

    def test_T04_all_stations_unavailable_returns_G(self) -> None:
        """T04: Exhaust all 7 stations -> F(No) -> G (Return Unavailable)."""
        req = BatteryRequest(
            request_id="REQ-T04",
            robot_id="ROBOT_5",
            battery_type=BatteryType.NMC_72V,
            min_soc=99.9,  # No station has 99.9% NMC_72V
        )
        res = self.agent.handle_battery_request(req)
        self.assertFalse(res.ok)
        self.assertIsNone(res.ticket)
        self.assertEqual(res.error_code, SwapErrorCode.NO_SUITABLE_BATTERY)
        self.assertEqual(len(res.checked_stations), 7)
        self.assertEqual(res.flow_trace[-1].node, "G")

    def test_T05_reject_pickup_wrong_station_wrong_robot_wrong_pin_and_max_attempts(self) -> None:
        """T05: P(No) -> Q for wrong station, wrong robot, wrong PIN, and 3x lockout."""
        res = self.agent.handle_battery_request(
            BatteryRequest(
                request_id="REQ-T05",
                robot_id="ROBOT_3",
                battery_type=BatteryType.LFP_48V,
                preferred_stations=["BATTERY_DEPOT_1"],
            )
        )
        assert res.ok and res.ticket is not None
        ticket = res.ticket
        wrong_pin = "000000" if ticket.pickup_pin != "000000" else "999999"

        # 1. Wrong station
        p_ws = self.agent.handle_robot_pickup(
            PickupRequest(ticket.reservation_id, "BATTERY_DEPOT_2", "ROBOT_3", ticket.pickup_pin)
        )
        self.assertFalse(p_ws.ok)
        self.assertEqual(p_ws.error_code, SwapErrorCode.WRONG_STATION)
        self.assertEqual([s.node for s in p_ws.flow_trace], ["N", "O", "P", "Q"])

        # 2. Wrong robot_id
        p_wr = self.agent.handle_robot_pickup(
            PickupRequest(ticket.reservation_id, ticket.station_id, "ROBOT_1", ticket.pickup_pin)
        )
        self.assertFalse(p_wr.ok)
        self.assertEqual(p_wr.error_code, SwapErrorCode.ROBOT_MISMATCH)

        # 3. Wrong PIN x2 -> still RESERVED_LOCKED
        for expected_rem in (2, 1):
            p_bad = self.agent.handle_robot_pickup(
                PickupRequest(ticket.reservation_id, ticket.station_id, "ROBOT_3", wrong_pin)
            )
            self.assertFalse(p_bad.ok)
            self.assertEqual(p_bad.error_code, SwapErrorCode.INVALID_PIN)
            self.assertEqual(p_bad.remaining_attempts, expected_rem)

        slot = self.agent.inventory.get_compartment(ticket.station_id, ticket.compartment_id)
        self.assertEqual(slot.status, SlotStatus.RESERVED_LOCKED)

        # 4. 3rd wrong PIN -> PIN_MAX_ATTEMPTS_EXCEEDED -> CANCELLED & lock released to AVAILABLE!
        p_lockout = self.agent.handle_robot_pickup(
            PickupRequest(ticket.reservation_id, ticket.station_id, "ROBOT_3", wrong_pin)
        )
        self.assertFalse(p_lockout.ok)
        self.assertEqual(p_lockout.error_code, SwapErrorCode.PIN_MAX_ATTEMPTS_EXCEEDED)
        self.assertEqual(p_lockout.remaining_attempts, 0)
        self.assertEqual(slot.status, SlotStatus.AVAILABLE)
        self.assertIsNone(slot.locked_by_reservation_id)
        internal_res = self.agent.get_reservation(ticket.reservation_id)
        assert internal_res is not None
        self.assertEqual(internal_res.status, ReservationStatus.CANCELLED)

    def test_T06_ttl_expiration_releases_compartment_lock(self) -> None:
        """T06: Expired reservation releases lock back to AVAILABLE and rejects late pickup."""
        res = self.agent.handle_battery_request(
            BatteryRequest(
                request_id="REQ-T06",
                robot_id="ROBOT_1",
                battery_type=BatteryType.LFP_48V,
                preferred_stations=["BATTERY_DEPOT_2"],
                ttl_seconds=120.0,
            )
        )
        assert res.ok and res.ticket is not None
        slot = self.agent.inventory.get_compartment(
            res.ticket.station_id, res.ticket.compartment_id
        )
        self.assertEqual(slot.status, SlotStatus.RESERVED_LOCKED)

        # Advance simulated clock past TTL
        self.clock.advance(125.0)

        pickup = self.agent.handle_robot_pickup(
            PickupRequest(
                res.ticket.reservation_id,
                res.ticket.station_id,
                "ROBOT_1",
                res.ticket.pickup_pin,
            )
        )
        self.assertFalse(pickup.ok)
        self.assertEqual(pickup.error_code, SwapErrorCode.RESERVATION_EXPIRED)
        self.assertEqual(slot.status, SlotStatus.AVAILABLE)
        self.assertIsNone(slot.locked_by_reservation_id)

    def test_T07_concurrent_requests_no_double_allocation(self) -> None:
        """T07: Two sequential requests for BATTERY_DEPOT_2 LFP_48V -> 2nd robot falls back."""
        # BATTERY_DEPOT_2 only has ONE valid LFP_48V (BAT-D2-01; BAT-D2-03 is overheated 51C)
        r1 = self.agent.handle_battery_request(
            BatteryRequest(
                request_id="REQ-T07-A",
                robot_id="ROBOT_1",
                battery_type=BatteryType.LFP_48V,
                preferred_stations=["BATTERY_DEPOT_2", "BATTERY_DEPOT_6"],
            )
        )
        r2 = self.agent.handle_battery_request(
            BatteryRequest(
                request_id="REQ-T07-B",
                robot_id="ROBOT_2",
                battery_type=BatteryType.LFP_48V,
                preferred_stations=["BATTERY_DEPOT_2", "BATTERY_DEPOT_6"],
            )
        )
        assert r1.ok and r1.ticket is not None
        assert r2.ok and r2.ticket is not None
        self.assertEqual(r1.ticket.station_id, "BATTERY_DEPOT_2")
        self.assertEqual(r2.ticket.station_id, "BATTERY_DEPOT_6")
        self.assertNotEqual(r1.ticket.battery_id, r2.ticket.battery_id)

    def test_T08_partner_depleted_battery_return_and_recharge_cycle(self) -> None:
        """T08: VinFast partner flow — pickup -> EMPTY (reserved) -> return depleted -> CHARGING -> AVAILABLE."""
        res = self.agent.handle_battery_request(
            BatteryRequest(
                request_id="REQ-T08",
                robot_id="ROBOT_1",
                battery_type=BatteryType.NMC_60V,
                preferred_stations=["BATTERY_DEPOT_2"],
            )
        )
        assert res.ok and res.ticket is not None
        ticket = res.ticket

        pickup = self.agent.handle_robot_pickup(
            PickupRequest(ticket.reservation_id, ticket.station_id, "ROBOT_1", ticket.pickup_pin)
        )
        self.assertTrue(pickup.ok)
        self.assertEqual(pickup.slot_status_after, SlotStatus.EMPTY)

        # Duplicate pickup attempt on already-picked reservation must fail
        dup_pickup = self.agent.handle_robot_pickup(
            PickupRequest(ticket.reservation_id, ticket.station_id, "ROBOT_1", ticket.pickup_pin)
        )
        self.assertFalse(dup_pickup.ok)
        self.assertEqual(dup_pickup.error_code, SwapErrorCode.RESERVATION_NOT_ACTIVE)

        depleted = Battery("CUST-EMPTY-08", BatteryType.NMC_60V, 3.5, 89.0, 35.0, 130)

        # Wrong robot trying to return into ROBOT_1's reserved EMPTY slot -> rejected!
        bad_ret = self.agent.handle_depleted_battery_return(
            BatteryReturnRequest(
                ticket.reservation_id,
                ticket.station_id,
                "ROBOT_2",
                ticket.compartment_id,
                depleted,
            )
        )
        self.assertFalse(bad_ret.ok)
        self.assertEqual(bad_ret.error_code, SwapErrorCode.ROBOT_MISMATCH)

        # Right robot returns customer's depleted battery to exact EMPTY slot -> CHARGING!
        ret = self.agent.handle_depleted_battery_return(
            BatteryReturnRequest(
                ticket.reservation_id,
                ticket.station_id,
                "ROBOT_1",
                ticket.compartment_id,
                depleted,
            )
        )
        self.assertTrue(ret.ok)
        self.assertEqual(ret.slot_status_after, SlotStatus.CHARGING)
        self.assertEqual([s.node for s in ret.flow_trace], ["R1", "R2", "R3", "R4"])

        slot = self.agent.inventory.get_compartment(ticket.station_id, ticket.compartment_id)
        self.assertEqual(slot.status, SlotStatus.CHARGING)
        self.assertIsNotNone(slot.battery)
        assert slot.battery is not None
        self.assertEqual(slot.battery.battery_id, "CUST-EMPTY-08")
        self.assertIsNone(slot.expected_return_reservation_id)

        internal_res = self.agent.get_reservation(ticket.reservation_id)
        assert internal_res is not None
        self.assertEqual(internal_res.status, ReservationStatus.COMPLETED)

        # Recharge completes -> slot becomes AVAILABLE again with incremented cycle count
        self.agent.inventory.complete_charging(ticket.station_id, ticket.compartment_id)
        self.assertEqual(slot.status, SlotStatus.AVAILABLE)
        self.assertEqual(slot.battery.soc, 100.0)
        self.assertEqual(slot.battery.cycle_count, 131)

    def test_T09_multi_request_batch_csp_mrv_backtracking(self) -> None:
        """T09: Asymmetrical constraints on 1 station — MRV + Backtracking avoids greedy trap."""
        station = SwapStation("MINI_DEPOT", "Mini Depot", 0.0, 0.0, "N_0_0")
        station.compartments["S1"] = Compartment(
            "S1", "MINI_DEPOT", SlotStatus.AVAILABLE,
            Battery("B_HIGH", BatteryType.LFP_48V, 97.0, 95.0, 30.0, 10),
        )
        station.compartments["S2"] = Compartment(
            "S2", "MINI_DEPOT", SlotStatus.AVAILABLE,
            Battery("B_MED", BatteryType.LFP_48V, 84.0, 90.0, 31.0, 20),
        )
        mini_agent = SwapStationAgent(StationInventory({"MINI_DEPOT": station}), clock=self.clock)

        # REQ-EASY arrives first (accepts >=80%), REQ-STRICT needs >=95%
        # Greedy order would waste B_HIGH on REQ-EASY and fail REQ-STRICT;
        # Batch CSP (MRV + Forward Checking) must satisfy BOTH simultaneously!
        reqs = [
            BatteryRequest("REQ-EASY", "ROBOT_1", BatteryType.LFP_48V, min_soc=80.0),
            BatteryRequest("REQ-STRICT", "ROBOT_2", BatteryType.LFP_48V, min_soc=95.0),
        ]
        results = mini_agent.handle_batch_battery_requests(reqs)
        self.assertTrue(results["REQ-EASY"].ok)
        self.assertTrue(results["REQ-STRICT"].ok)
        assert results["REQ-EASY"].ticket is not None
        assert results["REQ-STRICT"].ticket is not None
        self.assertEqual(results["REQ-STRICT"].ticket.battery_id, "B_HIGH")
        self.assertEqual(results["REQ-EASY"].ticket.battery_id, "B_MED")

    def test_T10_validation_duplicate_and_cancel_reservation(self) -> None:
        """T10: Invalid request, duplicate request_id guard, and explicit cancellation."""
        bad = self.agent.handle_battery_request(
            BatteryRequest("REQ-BAD", "ROBOT_1", BatteryType.LFP_48V, min_soc=150.0)
        )
        self.assertFalse(bad.ok)
        self.assertEqual(bad.error_code, SwapErrorCode.INVALID_REQUEST)

        ok = self.agent.handle_battery_request(
            BatteryRequest("REQ-DUP", "ROBOT_1", BatteryType.LFP_48V, preferred_stations=["BATTERY_DEPOT_1"])
        )
        self.assertTrue(ok.ok)
        assert ok.ticket is not None

        dup = self.agent.handle_battery_request(
            BatteryRequest("REQ-DUP", "ROBOT_2", BatteryType.LFP_48V)
        )
        self.assertFalse(dup.ok)
        self.assertEqual(dup.error_code, SwapErrorCode.DUPLICATE_REQUEST_ID)

        # Cancel ACTIVE reservation -> unlocks compartment back to AVAILABLE
        cancelled = self.agent.cancel_reservation(ok.ticket.reservation_id)
        self.assertTrue(cancelled)
        slot = self.agent.inventory.get_compartment(ok.ticket.station_id, ok.ticket.compartment_id)
        self.assertEqual(slot.status, SlotStatus.AVAILABLE)


if __name__ == "__main__":
    unittest.main(verbosity=2)
