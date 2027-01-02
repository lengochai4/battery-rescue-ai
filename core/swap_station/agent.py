"""Swap Station Agent implementing the complete A -> U flowchart & partner return flow.

Flowchart summary:
  Reservation Phase (Dispatcher -> Swap Station Agent):
    A: Receive Battery Request
    B: Find Suitable Station
    C: Check Battery Inventory
    D: Available Battery? (No -> E -> F -> C or G: Return Unavailable)
    H: CSP: Check Constraints (Fail -> E -> F -> C or G)
    I: Select Battery ID
    J: Create Reservation
    K: Lock Battery Compartment
    L: Generate Pickup PIN
    M: Send Reservation to Dispatcher

  Pickup Phase (Robot -> Swap Station Agent):
    N: Receive Robot Pickup Request
    O: Verify PIN / Robot ID
    P: Valid? (No -> Q: Reject Pickup)
    R: Unlock Compartment
    S: Confirm Battery Pickup
    T: Update Inventory (Close slot as EMPTY, reserved for depleted battery return)
    U: Finish

  Partner Return Phase (Robot -> Swap Station Agent, after rescuing customer EV):
    R1: Receive Depleted Battery Return
    R2: Verify Reservation / Robot / Reserved EMPTY Slot
    R3: Deposit Depleted Battery into Exact Slot
    R4: Close Slot & Set Status = CHARGING (Reservation -> COMPLETED)
"""

from __future__ import annotations

import hmac
import math
import secrets
import time
from pathlib import Path
from typing import Callable

from .csp_solver import solve_multi_request_csp, solve_single_station_csp
from .inventory import DEFAULT_MAP_JSON, StationInventory
from .models import (
    BatteryRequest,
    BatteryReturnRequest,
    BatteryReturnResponse,
    ConstraintEvaluation,
    FlowStepLog,
    PickupRequest,
    PickupResponse,
    Reservation,
    ReservationResponse,
    ReservationStatus,
    SlotStatus,
    SwapErrorCode,
)


class SwapStationAgent:
    """Autonomous agent managing third-party battery swap stations (A -> U + Return)."""

    def __init__(
        self,
        inventory: StationInventory,
        *,
        clock: Callable[[], float] = time.time,
        pin_length: int = 6,
        max_pin_attempts: int = 3,
    ) -> None:
        self.inventory = inventory
        self._clock = clock
        self._pin_length = pin_length
        self._max_pin_attempts = max_pin_attempts
        self._reservations: dict[str, Reservation] = {}
        self._request_to_reservation: dict[str, str] = {}
        self._res_counter: int = 0

    @classmethod
    def from_map_json(
        cls,
        map_json_path: Path | str = DEFAULT_MAP_JSON,
        *,
        seed_default_inventory: bool = True,
        clock: Callable[[], float] = time.time,
    ) -> "SwapStationAgent":
        """Build a ready-to-use `SwapStationAgent` loaded from `core/map_data.json`."""
        inv = StationInventory.from_map_json(
            map_json_path, seed_default_inventory=seed_default_inventory
        )
        return cls(inv, clock=clock)

    # ------------------------------------------------------------------
    # Internal logging, TTL cleanup & ID/PIN generation helpers
    # ------------------------------------------------------------------
    def _log(
        self, trace: list[FlowStepLog], node: str, label: str, detail: str
    ) -> None:
        trace.append(
            FlowStepLog(
                node=node,
                label=label,
                detail=detail,
                timestamp=self._clock(),
            )
        )

    def purge_expired_reservations(self) -> list[str]:
        """Expire any ACTIVE reservations past TTL and unlock their compartments."""
        now = self._clock()
        expired_ids: list[str] = []
        for res in self._reservations.values():
            if res.status == ReservationStatus.ACTIVE and now >= res.expires_at:
                res.status = ReservationStatus.EXPIRED
                self.inventory.release_compartment_lock(
                    res.station_id, res.compartment_id, res.reservation_id
                )
                expired_ids.append(res.reservation_id)
        return expired_ids

    def _next_reservation_id(self) -> str:
        self._res_counter += 1
        return f"RES-{self._res_counter:04d}"

    def _generate_pin(self) -> str:
        upper = 10**self._pin_length
        return f"{secrets.randbelow(upper):0{self._pin_length}d}"

    def _validate_battery_request(self, req: BatteryRequest) -> str | None:
        if not req.request_id or not req.request_id.strip():
            return "request_id must not be empty"
        if not req.robot_id or not req.robot_id.strip():
            return "robot_id must not be empty"
        if not (0.0 <= req.min_soc <= 100.0):
            return f"min_soc must be in [0, 100], got {req.min_soc}"
        if not (0.0 <= req.min_soh <= 100.0):
            return f"min_soh must be in [0, 100], got {req.min_soh}"
        if req.ttl_seconds <= 0:
            return f"ttl_seconds must be positive, got {req.ttl_seconds}"
        return None

    def _rank_candidate_stations(self, req: BatteryRequest) -> list[str]:
        """Step B: rank all eligible depots by preference and Euclidean proximity."""
        excluded = set(req.excluded_stations)
        all_ids = [sid for sid in self.inventory.stations if sid not in excluded]

        # Preferred stations from Dispatcher come first (in exact order)
        ordered: list[str] = []
        for sid in req.preferred_stations:
            if sid in self.inventory.stations and sid not in excluded and sid not in ordered:
                ordered.append(sid)

        remaining = [sid for sid in all_ids if sid not in ordered]
        ref_xy = req.target_coords or req.robot_coords
        if ref_xy is not None:
            rx, ry = ref_xy
            remaining.sort(
                key=lambda sid: (
                    math.hypot(
                        self.inventory.stations[sid].x - rx,
                        self.inventory.stations[sid].y - ry,
                    ),
                    sid,
                )
            )
        else:
            remaining.sort()

        ordered.extend(remaining)
        return ordered

    # ------------------------------------------------------------------
    # PHASE 1–3: Battery Request & Reservation (Flowchart A -> M / G)
    # ------------------------------------------------------------------
    def handle_battery_request(self, req: BatteryRequest) -> ReservationResponse:
        """Execute Steps A -> B -> C -> D -> (E -> F -> C | G) -> H -> I -> J -> K -> L -> M."""
        trace: list[FlowStepLog] = []
        self.purge_expired_reservations()

        # Step A: Receive Battery Request
        self._log(
            trace,
            "A",
            "Receive Battery Request",
            f"request_id={req.request_id}, robot={req.robot_id}, "
            f"type={req.battery_type.value}, min_soc={req.min_soc}%",
        )

        validation_err = self._validate_battery_request(req)
        if validation_err is not None:
            return ReservationResponse(
                ok=False,
                error_code=SwapErrorCode.INVALID_REQUEST,
                message=validation_err,
                flow_trace=trace,
            )

        if req.request_id in self._request_to_reservation:
            return ReservationResponse(
                ok=False,
                error_code=SwapErrorCode.DUPLICATE_REQUEST_ID,
                message=f"Duplicate request_id: {req.request_id}",
                flow_trace=trace,
            )

        # Step B: Find Suitable Station
        candidates = self._rank_candidate_stations(req)
        self._log(
            trace,
            "B",
            "Find Suitable Station",
            f"Ranked {len(candidates)} candidate station(s): {candidates}",
        )

        checked_stations: list[str] = []
        all_csp_evals: list[ConstraintEvaluation] = []
        selected_slot = None
        selected_station_id: str | None = None

        idx = 0
        while idx < len(candidates):
            sid = candidates[idx]
            checked_stations.append(sid)

            # Step C: Check Battery Inventory
            available_slots = self.inventory.get_available_slots(sid)
            self._log(
                trace,
                "C",
                "Check Battery Inventory",
                f"Station {sid}: {len(available_slots)} AVAILABLE compartment(s)",
            )

            # Step D: Available Battery?
            if not available_slots:
                self._log(
                    trace,
                    "D",
                    "Available Battery?",
                    f"No available battery at {sid}",
                )
            else:
                self._log(
                    trace,
                    "D",
                    "Available Battery?",
                    f"Yes ({len(available_slots)} available slot(s) at {sid})",
                )

                # Step H: CSP: Check Constraints
                chosen, evals = solve_single_station_csp(req, available_slots)
                all_csp_evals.extend(evals)
                passed_count = sum(1 for e in evals if e.passed)
                self._log(
                    trace,
                    "H",
                    "CSP: Check Constraints",
                    f"Station {sid}: {passed_count}/{len(evals)} slot(s) satisfied CSP constraints",
                )

                if chosen is not None and chosen.battery is not None:
                    selected_slot = chosen
                    selected_station_id = sid
                    # Step I: Select Battery ID
                    self._log(
                        trace,
                        "I",
                        "Select Battery ID",
                        f"Selected {chosen.battery.battery_id} in {chosen.compartment_id} "
                        f"(SoC={chosen.battery.soc}%, SoH={chosen.battery.soh}%, "
                        f"Temp={chosen.battery.temperature}C)",
                    )
                    break

            # Step E: Search Other Stations (when D=No OR H found 0 valid batteries)
            idx += 1
            self._log(
                trace,
                "E",
                "Search Other Stations",
                f"Station {sid} unsuitable; remaining stations={len(candidates) - idx}",
            )

            # Step F: Another Station Available?
            has_more = idx < len(candidates)
            self._log(
                trace,
                "F",
                "Another Station Available?",
                "Yes -> continue checking next station" if has_more else "No -> all stations exhausted",
            )

        # Step G: Return Unavailable
        if selected_slot is None or selected_station_id is None or selected_slot.battery is None:
            self._log(
                trace,
                "G",
                "Return Unavailable",
                f"No suitable battery found across {len(checked_stations)} station(s)",
            )
            return ReservationResponse(
                ok=False,
                error_code=SwapErrorCode.NO_SUITABLE_BATTERY,
                message=f"No station has a {req.battery_type.value} battery satisfying CSP constraints.",
                checked_stations=checked_stations,
                csp_trace=all_csp_evals,
                flow_trace=trace,
            )

        # Steps J -> K -> L -> M: create reservation, lock slot, generate PIN, dispatch ticket
        return self._finalize_reservation(
            req=req,
            selected_slot=selected_slot,
            checked_stations=checked_stations,
            csp_evals=all_csp_evals,
            trace=trace,
        )

    def _finalize_reservation(
        self,
        *,
        req: BatteryRequest,
        selected_slot,
        checked_stations: list[str],
        csp_evals: list[ConstraintEvaluation],
        trace: list[FlowStepLog],
    ) -> ReservationResponse:
        """Execute Steps J -> K -> L -> M on a validated, selected compartment."""
        assert selected_slot.battery is not None
        selected_station_id = selected_slot.station_id
        now = self._clock()
        reservation_id = self._next_reservation_id()
        station = self.inventory.get_station(selected_station_id)
        pickup_pin = self._generate_pin()

        reservation = Reservation(
            reservation_id=reservation_id,
            request_id=req.request_id,
            robot_id=req.robot_id,
            station_id=selected_station_id,
            access_node=station.access_node,
            compartment_id=selected_slot.compartment_id,
            battery_id=selected_slot.battery.battery_id,
            battery_type=selected_slot.battery.battery_type,
            pickup_pin=pickup_pin,
            created_at=now,
            expires_at=now + req.ttl_seconds,
            status=ReservationStatus.ACTIVE,
            max_attempts=self._max_pin_attempts,
        )
        self._reservations[reservation_id] = reservation
        self._request_to_reservation[req.request_id] = reservation_id
        self._log(
            trace,
            "J",
            "Create Reservation",
            f"Created {reservation_id} for {req.robot_id} at {selected_station_id} "
            f"(TTL={req.ttl_seconds}s)",
        )

        self.inventory.lock_compartment(
            selected_station_id, selected_slot.compartment_id, reservation_id
        )
        self._log(
            trace,
            "K",
            "Lock Battery Compartment",
            f"Locked {selected_slot.compartment_id} (AVAILABLE -> RESERVED_LOCKED)",
        )

        self._log(
            trace,
            "L",
            "Generate Pickup PIN",
            f"Generated {self._pin_length}-digit secure pickup PIN (max_attempts={self._max_pin_attempts})",
        )

        ticket = reservation.to_ticket()
        self._log(
            trace,
            "M",
            "Send Reservation to Dispatcher",
            f"Dispatched ticket {reservation_id}: station={ticket.station_id} "
            f"({ticket.access_node}), slot={ticket.compartment_id}, battery={ticket.battery_id}",
        )

        return ReservationResponse(
            ok=True,
            ticket=ticket,
            message="Battery reserved and compartment locked successfully.",
            checked_stations=checked_stations,
            csp_trace=csp_evals,
            flow_trace=trace,
        )

    def handle_batch_battery_requests(
        self, requests: list[BatteryRequest]
    ) -> dict[str, ReservationResponse]:
        """Solve a simultaneous batch of battery requests using global multi-variable CSP.

        Enforces `C6_ALL_DIFFERENT` across all concurrent requests and preserves exact
        MRV + Forward Checking backtracking assignments even inside the same station.
        """
        self.purge_expired_reservations()
        # Validate every request first
        valid_requests: list[BatteryRequest] = []
        responses: dict[str, ReservationResponse] = {}
        for req in requests:
            err = self._validate_battery_request(req)
            if err is not None:
                responses[req.request_id] = ReservationResponse(
                    ok=False, error_code=SwapErrorCode.INVALID_REQUEST, message=err
                )
            elif req.request_id in self._request_to_reservation:
                responses[req.request_id] = ReservationResponse(
                    ok=False,
                    error_code=SwapErrorCode.DUPLICATE_REQUEST_ID,
                    message=f"Duplicate request_id: {req.request_id}",
                )
            else:
                valid_requests.append(req)

        # Build candidate pool respecting preferred/excluded station filters when consistent
        all_available = []
        for sid in sorted(self.inventory.stations.keys()):
            all_available.extend(self.inventory.get_available_slots(sid))

        csp_sol = solve_multi_request_csp(valid_requests, all_available)
        if csp_sol.satisfiable:
            for req in valid_requests:
                chosen = csp_sol.assignments[req.request_id]
                trace: list[FlowStepLog] = []
                self._log(trace, "A", "Receive Battery Request", f"batch request_id={req.request_id}, robot={req.robot_id}")
                self._log(trace, "B", "Find Suitable Station", f"Global CSP assigned station {chosen.station_id}")
                self._log(trace, "C", "Check Battery Inventory", f"Station {chosen.station_id} inventory checked")
                self._log(trace, "D", "Available Battery?", f"Yes ({chosen.compartment_id})")
                self._log(trace, "H", "CSP: Check Constraints", "Global multi-request CSP (C1..C6 AllDifferent) satisfied")
                assert chosen.battery is not None
                self._log(trace, "I", "Select Battery ID", f"Selected {chosen.battery.battery_id} in {chosen.compartment_id}")
                responses[req.request_id] = self._finalize_reservation(
                    req=req,
                    selected_slot=chosen,
                    checked_stations=[chosen.station_id],
                    csp_evals=[e for e in csp_sol.evaluations if e.station_id == chosen.station_id],
                    trace=trace,
                )
            return responses

        # Partial fallback: process sequentially so satisfiable subset still succeeds
        for req in valid_requests:
            responses[req.request_id] = self.handle_battery_request(req)
        return responses

    # ------------------------------------------------------------------
    # PHASE 4: Robot Pickup Verification & Dispense (Flowchart N -> U / Q)
    # ------------------------------------------------------------------
    def handle_robot_pickup(self, pickup_req: PickupRequest) -> PickupResponse:
        """Execute Steps N -> O -> P -> (Q: Reject | R -> S -> T -> U)."""
        trace: list[FlowStepLog] = []
        self.purge_expired_reservations()

        # Step N: Receive Robot Pickup Request
        self._log(
            trace,
            "N",
            "Receive Robot Pickup Request",
            f"reservation_id={pickup_req.reservation_id}, station={pickup_req.station_id}, "
            f"robot={pickup_req.robot_id}",
        )

        # Step O: Verify PIN / Robot ID
        res = self._reservations.get(pickup_req.reservation_id)
        self._log(
            trace,
            "O",
            "Verify PIN / Robot ID",
            f"Checking reservation existence, active status, station, robot_id, and PIN",
        )

        def _reject(
            code: SwapErrorCode, msg: str, remaining: int | None = None
        ) -> PickupResponse:
            self._log(trace, "P", "Valid?", f"No ({code.value})")
            self._log(trace, "Q", "Reject Pickup", msg)
            return PickupResponse(
                ok=False,
                reservation_id=pickup_req.reservation_id,
                station_id=pickup_req.station_id,
                compartment_id=res.compartment_id if res else None,
                error_code=code,
                message=msg,
                remaining_attempts=remaining,
                flow_trace=trace,
            )

        if res is None:
            return _reject(
                SwapErrorCode.RESERVATION_NOT_FOUND,
                f"Reservation '{pickup_req.reservation_id}' does not exist.",
            )

        if res.status == ReservationStatus.EXPIRED:
            return _reject(
                SwapErrorCode.RESERVATION_EXPIRED,
                f"Reservation '{res.reservation_id}' expired; compartment lock was released.",
            )

        if res.status != ReservationStatus.ACTIVE:
            return _reject(
                SwapErrorCode.RESERVATION_NOT_ACTIVE,
                f"Reservation '{res.reservation_id}' is not ACTIVE (status={res.status.value}).",
            )

        if res.station_id != pickup_req.station_id:
            return _reject(
                SwapErrorCode.WRONG_STATION,
                f"Wrong station: expected {res.station_id}, got {pickup_req.station_id}.",
            )

        if res.robot_id != pickup_req.robot_id:
            return _reject(
                SwapErrorCode.ROBOT_MISMATCH,
                f"Robot mismatch: expected {res.robot_id}, got {pickup_req.robot_id}.",
            )

        pin_ok = hmac.compare_digest(res.pickup_pin, str(pickup_req.pin_code))
        if not pin_ok:
            res.failed_attempts += 1
            remaining = max(0, res.max_attempts - res.failed_attempts)
            if res.failed_attempts >= res.max_attempts:
                res.status = ReservationStatus.CANCELLED
                self.inventory.release_compartment_lock(
                    res.station_id, res.compartment_id, res.reservation_id
                )
                return _reject(
                    SwapErrorCode.PIN_MAX_ATTEMPTS_EXCEEDED,
                    f"PIN failed {res.failed_attempts}/{res.max_attempts} times; "
                    f"reservation cancelled and compartment unlocked back to AVAILABLE.",
                    remaining=0,
                )
            return _reject(
                SwapErrorCode.INVALID_PIN,
                f"Invalid pickup PIN ({remaining} attempt(s) remaining).",
                remaining=remaining,
            )

        # Step P: Valid? -> Yes
        self._log(
            trace,
            "P",
            "Valid?",
            f"Yes (station={res.station_id}, robot={res.robot_id}, PIN verified)",
        )

        # Step R: Unlock Compartment
        self.inventory.unlock_compartment(
            res.station_id, res.compartment_id, res.reservation_id
        )
        self._log(
            trace,
            "R",
            "Unlock Compartment",
            f"Unlocked {res.compartment_id} (RESERVED_LOCKED -> UNLOCKED)",
        )

        # Step S & T: Confirm Battery Pickup & Update Inventory (close slot as EMPTY awaiting return)
        dispensed_battery = self.inventory.mark_slot_empty_for_return(
            res.station_id, res.compartment_id, res.reservation_id, res.robot_id
        )
        res.picked_up_at = self._clock()
        res.status = ReservationStatus.AWAITING_RETURN

        self._log(
            trace,
            "S",
            "Confirm Battery Pickup",
            f"Robot {res.robot_id} retrieved {dispensed_battery.battery_id} "
            f"(SoC={dispensed_battery.soc}%)",
        )
        self._log(
            trace,
            "T",
            "Update Inventory",
            f"Closed {res.compartment_id} as EMPTY (reserved for depleted battery return "
            f"by {res.robot_id} / {res.reservation_id})",
        )

        # Step U: Finish
        self._log(
            trace,
            "U",
            "Finish",
            f"Pickup transaction completed for {res.reservation_id}",
        )

        return PickupResponse(
            ok=True,
            reservation_id=res.reservation_id,
            station_id=res.station_id,
            compartment_id=res.compartment_id,
            battery=dispensed_battery,
            slot_status_after=SlotStatus.EMPTY,
            message="Battery pickup confirmed. Compartment closed as EMPTY awaiting depleted return.",
            flow_trace=trace,
        )

    # ------------------------------------------------------------------
    # PARTNER AGREEMENT EXTENSION: Depleted Battery Return (R1 -> R4)
    # ------------------------------------------------------------------
    def handle_depleted_battery_return(
        self, return_req: BatteryReturnRequest
    ) -> BatteryReturnResponse:
        """Accept the customer's depleted battery back into the exact reserved EMPTY slot."""
        trace: list[FlowStepLog] = []
        self._log(
            trace,
            "R1",
            "Receive Depleted Battery Return",
            f"reservation_id={return_req.reservation_id}, robot={return_req.robot_id}, "
            f"station={return_req.station_id}, slot={return_req.compartment_id}, "
            f"depleted_battery={return_req.depleted_battery.battery_id} "
            f"(SoC={return_req.depleted_battery.soc}%)",
        )

        res = self._reservations.get(return_req.reservation_id)
        if res is None:
            return BatteryReturnResponse(
                ok=False,
                reservation_id=return_req.reservation_id,
                station_id=return_req.station_id,
                compartment_id=return_req.compartment_id,
                error_code=SwapErrorCode.RESERVATION_NOT_FOUND,
                message=f"Reservation '{return_req.reservation_id}' not found.",
                flow_trace=trace,
            )

        if res.status != ReservationStatus.AWAITING_RETURN:
            return BatteryReturnResponse(
                ok=False,
                reservation_id=res.reservation_id,
                station_id=return_req.station_id,
                compartment_id=return_req.compartment_id,
                error_code=SwapErrorCode.INVALID_RETURN_STATE,
                message=f"Reservation '{res.reservation_id}' is not AWAITING_RETURN "
                f"(status={res.status.value}).",
                flow_trace=trace,
            )

        if res.station_id != return_req.station_id:
            return BatteryReturnResponse(
                ok=False,
                reservation_id=res.reservation_id,
                station_id=return_req.station_id,
                compartment_id=return_req.compartment_id,
                error_code=SwapErrorCode.WRONG_STATION,
                message=f"Must return depleted battery to original station {res.station_id}.",
                flow_trace=trace,
            )

        if res.robot_id != return_req.robot_id:
            return BatteryReturnResponse(
                ok=False,
                reservation_id=res.reservation_id,
                station_id=return_req.station_id,
                compartment_id=return_req.compartment_id,
                error_code=SwapErrorCode.ROBOT_MISMATCH,
                message=f"Expected return from {res.robot_id}, got {return_req.robot_id}.",
                flow_trace=trace,
            )

        if res.compartment_id != return_req.compartment_id:
            return BatteryReturnResponse(
                ok=False,
                reservation_id=res.reservation_id,
                station_id=return_req.station_id,
                compartment_id=return_req.compartment_id,
                error_code=SwapErrorCode.WRONG_COMPARTMENT,
                message=f"Must deposit into reserved EMPTY compartment {res.compartment_id}.",
                flow_trace=trace,
            )

        self._log(
            trace,
            "R2",
            "Verify Return Slot & Reservation",
            f"Verified reserved EMPTY slot {res.compartment_id} for {res.robot_id}",
        )

        self.inventory.deposit_depleted_battery(
            station_id=res.station_id,
            compartment_id=res.compartment_id,
            reservation_id=res.reservation_id,
            robot_id=res.robot_id,
            depleted_battery=return_req.depleted_battery,
        )
        self._log(
            trace,
            "R3",
            "Deposit Depleted Battery",
            f"Deposited {return_req.depleted_battery.battery_id} into {res.compartment_id}",
        )

        res.returned_at = self._clock()
        res.returned_battery_id = return_req.depleted_battery.battery_id
        res.status = ReservationStatus.COMPLETED
        self._log(
            trace,
            "R4",
            "Close Slot & Start Charging",
            f"Slot {res.compartment_id} set to CHARGING; reservation {res.reservation_id} -> COMPLETED",
        )

        return BatteryReturnResponse(
            ok=True,
            reservation_id=res.reservation_id,
            station_id=res.station_id,
            compartment_id=res.compartment_id,
            slot_status_after=SlotStatus.CHARGING,
            message="Depleted battery returned; compartment locked for CHARGING.",
            flow_trace=trace,
        )

    # ------------------------------------------------------------------
    # Utility / Inspection / Cancellation helpers
    # ------------------------------------------------------------------
    def cancel_reservation(self, reservation_id: str) -> bool:
        """Allow Dispatcher to cancel an ACTIVE reservation and unlock its compartment."""
        res = self._reservations.get(reservation_id)
        if res is None or res.status != ReservationStatus.ACTIVE:
            return False
        res.status = ReservationStatus.CANCELLED
        self.inventory.release_compartment_lock(
            res.station_id, res.compartment_id, res.reservation_id
        )
        return True

    def get_reservation(self, reservation_id: str) -> Reservation | None:
        return self._reservations.get(reservation_id)

    def get_inventory_snapshot(self) -> dict[str, object]:
        self.purge_expired_reservations()
        return self.inventory.snapshot()
