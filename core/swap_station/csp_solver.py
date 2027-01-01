"""Constraint Satisfaction Problem (CSP) solver for Swap Station battery allocation.

Implements Steps H (`CSP: Check Constraints`) and I (`Select Battery ID`):
- Hard unary constraints (C1..C5):
    C1_SLOT_AVAILABLE : slot.status == AVAILABLE and slot.battery is not None
    C2_TYPE_MATCH     : battery.battery_type == request.battery_type
    C3_MIN_SOC        : battery.soc >= request.min_soc
    C4_MIN_SOH        : battery.soh >= request.min_soh
    C5_MAX_TEMP       : battery.temperature <= request.max_temp
- Hard binary/global constraint (C6):
    C6_ALL_DIFFERENT  : distinct requests cannot be assigned the same compartment/battery
- Value ordering (Step I):
    highest SoC -> highest SoH -> lowest temperature -> lowest cycle_count -> compartment_id
- Search strategy for multi-request batches:
    Node Consistency + MRV (Minimum Remaining Values) + Forward Checking + Backtracking
"""

from __future__ import annotations

from dataclasses import dataclass, field

from .models import (
    BatteryRequest,
    Compartment,
    ConstraintEvaluation,
    SlotStatus,
)


@dataclass
class CSPSolution:
    """Result of solving CSP for one or multiple battery requests."""

    satisfiable: bool
    assignments: dict[str, Compartment] = field(default_factory=dict)  # request_id -> Compartment
    evaluations: list[ConstraintEvaluation] = field(default_factory=list)


def evaluate_slot_constraints(
    request: BatteryRequest,
    slot: Compartment,
    already_assigned_slot_keys: set[tuple[str, str]] | None = None,
) -> ConstraintEvaluation:
    """Evaluate all 6 hard constraints on a single `(request, compartment)` pair."""
    violated: list[str] = []
    battery = slot.battery

    if slot.status != SlotStatus.AVAILABLE or battery is None:
        violated.append(f"C1_SLOT_AVAILABLE(status={slot.status.value})")
    else:
        if battery.battery_type != request.battery_type:
            violated.append(
                f"C2_TYPE_MATCH(got={battery.battery_type.value}, need={request.battery_type.value})"
            )
        if battery.soc < request.min_soc:
            violated.append(f"C3_MIN_SOC(got={battery.soc:.1f}, min={request.min_soc:.1f})")
        if battery.soh < request.min_soh:
            violated.append(f"C4_MIN_SOH(got={battery.soh:.1f}, min={request.min_soh:.1f})")
        if battery.temperature > request.max_temp:
            violated.append(
                f"C5_MAX_TEMP(got={battery.temperature:.1f}, max={request.max_temp:.1f})"
            )

    if already_assigned_slot_keys is not None:
        if (slot.station_id, slot.compartment_id) in already_assigned_slot_keys:
            violated.append("C6_ALL_DIFFERENT(already_assigned)")

    return ConstraintEvaluation(
        station_id=slot.station_id,
        compartment_id=slot.compartment_id,
        battery_id=battery.battery_id if battery else None,
        passed=len(violated) == 0,
        violated_constraints=violated,
    )


def battery_quality_key(slot: Compartment) -> tuple[float, float, float, int, str]:
    """Deterministic ranking key for Step I (`Select Battery ID`).

    Lower tuple is better: higher SoC, higher SoH, cooler temperature, fewer cycles.
    """
    assert slot.battery is not None
    b = slot.battery
    return (-b.soc, -b.soh, b.temperature, b.cycle_count, slot.compartment_id)


def solve_single_station_csp(
    request: BatteryRequest,
    candidate_slots: list[Compartment],
) -> tuple[Compartment | None, list[ConstraintEvaluation]]:
    """Steps H & I for a single request at one station.

    Returns `(selected_compartment_or_None, detailed_evaluations)`.
    """
    evaluations: list[ConstraintEvaluation] = []
    valid_slots: list[Compartment] = []

    for slot in candidate_slots:
        ev = evaluate_slot_constraints(request, slot)
        evaluations.append(ev)
        if ev.passed:
            valid_slots.append(slot)

    if not valid_slots:
        return None, evaluations

    valid_slots.sort(key=battery_quality_key)
    return valid_slots[0], evaluations


def solve_multi_request_csp(
    requests: list[BatteryRequest],
    candidate_slots: list[Compartment],
) -> CSPSolution:
    """Solve multi-request battery allocation with MRV + Forward Checking + Backtracking.

    Guarantees `C1..C5` per request and global `C6_ALL_DIFFERENT` across all requests.
    """
    if not requests:
        return CSPSolution(satisfiable=True, assignments={}, evaluations=[])

    # 1. Node Consistency: filter unary domain for each request variable
    domains: dict[str, list[Compartment]] = {}
    all_evals: list[ConstraintEvaluation] = []

    for req in requests:
        valid: list[Compartment] = []
        for slot in candidate_slots:
            ev = evaluate_slot_constraints(req, slot)
            all_evals.append(ev)
            if ev.passed:
                valid.append(slot)
        # Value ordering: best quality batteries tried first
        valid.sort(key=battery_quality_key)
        domains[req.request_id] = valid
        if not valid:
            return CSPSolution(satisfiable=False, assignments={}, evaluations=all_evals)

    # 2. Backtracking search with MRV + Forward Checking for C6_ALL_DIFFERENT
    assignments: dict[str, Compartment] = {}
    used_keys: set[tuple[str, str]] = set()
    req_ids = [r.request_id for r in requests]

    def _backtrack(current_domains: dict[str, list[Compartment]]) -> bool:
        if len(assignments) == len(req_ids):
            return True

        # MRV heuristic: choose unassigned variable with smallest remaining domain
        unassigned = [rid for rid in req_ids if rid not in assignments]
        var_id = min(unassigned, key=lambda rid: (len(current_domains[rid]), rid))

        for slot in current_domains[var_id]:
            slot_key = (slot.station_id, slot.compartment_id)
            if slot_key in used_keys:
                continue

            assignments[var_id] = slot
            used_keys.add(slot_key)

            # Forward Checking: prune chosen slot from all remaining unassigned domains
            next_domains: dict[str, list[Compartment]] = {}
            wipeout = False
            for other_id in unassigned:
                if other_id == var_id:
                    continue
                pruned = [
                    s
                    for s in current_domains[other_id]
                    if (s.station_id, s.compartment_id) != slot_key
                ]
                if not pruned:
                    wipeout = True
                    break
                next_domains[other_id] = pruned

            if not wipeout and _backtrack(next_domains):
                return True

            # Undo assignment (backtrack)
            del assignments[var_id]
            used_keys.remove(slot_key)

        return False

    ok = _backtrack(domains)
    return CSPSolution(
        satisfiable=ok,
        assignments=dict(assignments) if ok else {},
        evaluations=all_evals,
    )
