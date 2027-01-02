"""Station inventory manager for the 7 third-party battery depots in `core/map_data.json`.

Manages compartment states, locking/unlocking, VinFast-style EMPTY return-slot
reservation, depleted battery return into CHARGING, and JSON snapshots.
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from .models import (
    Battery,
    BatteryType,
    Compartment,
    SlotStatus,
    SwapStation,
)

DEFAULT_MAP_JSON = Path(__file__).resolve().parent.parent / "map_data.json"


class StationInventory:
    """In-memory inventory across all third-party swap stations."""

    def __init__(self, stations: dict[str, SwapStation]) -> None:
        self.stations: dict[str, SwapStation] = stations

    @classmethod
    def from_map_json(
        cls,
        map_json_path: Path | str = DEFAULT_MAP_JSON,
        *,
        seed_default_inventory: bool = True,
    ) -> "StationInventory":
        """Load the 7 `BATTERY_DEPOT_*` definitions directly from `core/map_data.json`."""
        data = json.loads(Path(map_json_path).read_text(encoding="utf-8"))
        stations: dict[str, SwapStation] = {}

        for raw in data.get("battery_depots", []):
            sid = raw["id"]
            stations[sid] = SwapStation(
                station_id=sid,
                name=raw.get("name", sid),
                x=float(raw["x"]),
                y=float(raw["y"]),
                access_node=raw["access_node"],
                online=True,
                compartments={},
            )

        inv = cls(stations)
        if seed_default_inventory:
            inv._populate_default_seed()
        return inv

    def _populate_default_seed(self) -> None:
        """Populate realistic, diverse 4-slot cabinets across BATTERY_DEPOT_1..7.

        Intentionally includes edge cases (overheated battery, degraded SOH,
        charging slots, faulty slot, and an all-busy station BATTERY_DEPOT_5)
        so all branches of the A->U flowchart & CSP constraints are testable.
        """
        seed_specs: dict[str, list[tuple[SlotStatus, Battery | None]]] = {
            "BATTERY_DEPOT_1": [
                (SlotStatus.AVAILABLE, Battery("BAT-D1-01", BatteryType.LFP_48V, 96.0, 95.0, 31.0, 42)),
                (SlotStatus.CHARGING, Battery("BAT-D1-02", BatteryType.NMC_60V, 52.0, 92.0, 38.0, 88)),
                (SlotStatus.AVAILABLE, Battery("BAT-D1-03", BatteryType.NMC_60V, 89.0, 90.0, 33.5, 65)),
                (SlotStatus.AVAILABLE, Battery("BAT-D1-04", BatteryType.LFP_48V, 84.0, 88.0, 34.0, 120)),
            ],
            "BATTERY_DEPOT_2": [
                (SlotStatus.AVAILABLE, Battery("BAT-D2-01", BatteryType.LFP_48V, 92.0, 94.0, 32.0, 50)),
                (SlotStatus.AVAILABLE, Battery("BAT-D2-02", BatteryType.NMC_60V, 95.0, 96.0, 30.5, 31)),
                # Overheated battery (51C > 45C) -> rejected by CSP C5_MAX_TEMP
                (SlotStatus.AVAILABLE, Battery("BAT-D2-03", BatteryType.LFP_48V, 99.0, 97.0, 51.0, 20)),
                (SlotStatus.EMPTY, None),
            ],
            "BATTERY_DEPOT_3": [
                (SlotStatus.AVAILABLE, Battery("BAT-D3-01", BatteryType.NMC_72V, 98.0, 96.0, 29.5, 18)),
                (SlotStatus.AVAILABLE, Battery("BAT-D3-02", BatteryType.LFP_48V, 88.0, 91.0, 33.0, 74)),
                (SlotStatus.CHARGING, Battery("BAT-D3-03", BatteryType.NMC_60V, 64.0, 89.0, 39.0, 95)),
                (SlotStatus.AVAILABLE, Battery("BAT-D3-04", BatteryType.NMC_72V, 82.0, 87.0, 35.0, 110)),
            ],
            "BATTERY_DEPOT_4": [
                (SlotStatus.AVAILABLE, Battery("BAT-D4-01", BatteryType.LFP_48V, 94.0, 93.0, 31.5, 60)),
                # Degraded SOH (71% < 80%) -> rejected by CSP C4_MIN_SOH
                (SlotStatus.AVAILABLE, Battery("BAT-D4-02", BatteryType.NMC_60V, 97.0, 71.0, 32.0, 410)),
                (SlotStatus.AVAILABLE, Battery("BAT-D4-03", BatteryType.NMC_72V, 91.0, 92.0, 33.0, 52)),
                (SlotStatus.CHARGING, Battery("BAT-D4-04", BatteryType.LFP_48V, 45.0, 95.0, 37.0, 30)),
            ],
            # All busy / faulty -> exercises D(No) -> E -> F(Yes) station fallback!
            "BATTERY_DEPOT_5": [
                (SlotStatus.CHARGING, Battery("BAT-D5-01", BatteryType.LFP_48V, 48.0, 91.0, 39.0, 85)),
                (SlotStatus.CHARGING, Battery("BAT-D5-02", BatteryType.NMC_60V, 61.0, 90.0, 40.0, 92)),
                (SlotStatus.FAULTY, Battery("BAT-D5-03", BatteryType.NMC_72V, 85.0, 62.0, 48.0, 520)),
                (SlotStatus.EMPTY, None),
            ],
            "BATTERY_DEPOT_6": [
                (SlotStatus.AVAILABLE, Battery("BAT-D6-01", BatteryType.LFP_48V, 97.0, 98.0, 29.0, 15)),
                (SlotStatus.AVAILABLE, Battery("BAT-D6-02", BatteryType.NMC_60V, 99.0, 97.0, 30.0, 12)),
                (SlotStatus.AVAILABLE, Battery("BAT-D6-03", BatteryType.NMC_72V, 93.0, 95.0, 31.0, 28)),
                (SlotStatus.AVAILABLE, Battery("BAT-D6-04", BatteryType.LFP_48V, 90.0, 94.0, 32.5, 44)),
            ],
            "BATTERY_DEPOT_7": [
                (SlotStatus.AVAILABLE, Battery("BAT-D7-01", BatteryType.LFP_48V, 86.0, 90.0, 34.0, 102)),
                (SlotStatus.AVAILABLE, Battery("BAT-D7-02", BatteryType.NMC_60V, 93.0, 91.0, 32.5, 67)),
                (SlotStatus.CHARGING, Battery("BAT-D7-03", BatteryType.NMC_72V, 40.0, 94.0, 36.5, 55)),
                (SlotStatus.AVAILABLE, Battery("BAT-D7-04", BatteryType.LFP_48V, 76.0, 92.0, 33.0, 80)),
            ],
        }

        for sid, station in self.stations.items():
            specs = seed_specs.get(
                sid,
                [
                    (
                        SlotStatus.AVAILABLE,
                        Battery(f"BAT-{sid}-01", BatteryType.LFP_48V, 95.0, 95.0, 31.0, 25),
                    )
                ],
            )
            for idx, (status, battery) in enumerate(specs, start=1):
                cid = f"{sid}_SLOT_{idx}"
                station.compartments[cid] = Compartment(
                    compartment_id=cid,
                    station_id=sid,
                    status=status,
                    battery=battery,
                )

    # ------------------------------------------------------------------
    # Query helpers
    # ------------------------------------------------------------------
    def get_station(self, station_id: str) -> SwapStation:
        if station_id not in self.stations:
            raise KeyError(f"Unknown station_id: {station_id}")
        return self.stations[station_id]

    def get_compartment(self, station_id: str, compartment_id: str) -> Compartment:
        station = self.get_station(station_id)
        if compartment_id not in station.compartments:
            raise KeyError(f"Unknown compartment_id '{compartment_id}' in '{station_id}'")
        return station.compartments[compartment_id]

    def get_available_slots(self, station_id: str) -> list[Compartment]:
        """Step C: return compartments currently AVAILABLE with a battery inside."""
        station = self.get_station(station_id)
        if not station.online:
            return []
        return [
            slot
            for slot in station.compartments.values()
            if slot.status == SlotStatus.AVAILABLE and slot.battery is not None
        ]

    # ------------------------------------------------------------------
    # State transitions (Steps K, R, T, R3-R4, rollback, & recharge)
    # ------------------------------------------------------------------
    def lock_compartment(
        self, station_id: str, compartment_id: str, reservation_id: str
    ) -> Compartment:
        """Step K: AVAILABLE -> RESERVED_LOCKED."""
        slot = self.get_compartment(station_id, compartment_id)
        if slot.status != SlotStatus.AVAILABLE or slot.battery is None:
            raise RuntimeError(
                f"Cannot lock compartment {compartment_id}: status={slot.status.value}"
            )
        slot.status = SlotStatus.RESERVED_LOCKED
        slot.locked_by_reservation_id = reservation_id
        return slot

    def release_compartment_lock(
        self, station_id: str, compartment_id: str, reservation_id: str
    ) -> Compartment:
        """Rollback lock on TTL expiry / cancellation / max PIN attempts."""
        slot = self.get_compartment(station_id, compartment_id)
        if (
            slot.status == SlotStatus.RESERVED_LOCKED
            and slot.locked_by_reservation_id == reservation_id
        ):
            slot.status = SlotStatus.AVAILABLE if slot.battery is not None else SlotStatus.EMPTY
            slot.locked_by_reservation_id = None
        return slot

    def unlock_compartment(
        self, station_id: str, compartment_id: str, reservation_id: str
    ) -> Compartment:
        """Step R: RESERVED_LOCKED -> UNLOCKED."""
        slot = self.get_compartment(station_id, compartment_id)
        if (
            slot.status != SlotStatus.RESERVED_LOCKED
            or slot.locked_by_reservation_id != reservation_id
        ):
            raise RuntimeError(
                f"Cannot unlock compartment {compartment_id} for reservation {reservation_id}"
            )
        slot.status = SlotStatus.UNLOCKED
        return slot

    def mark_slot_empty_for_return(
        self,
        station_id: str,
        compartment_id: str,
        reservation_id: str,
        robot_id: str,
    ) -> Battery:
        """Step S/T (VinFast partner agreement): dispense full battery, close door as EMPTY
        and bind this exact slot to await the robot's depleted battery return.
        """
        slot = self.get_compartment(station_id, compartment_id)
        if (
            slot.status != SlotStatus.UNLOCKED
            or slot.locked_by_reservation_id != reservation_id
            or slot.battery is None
        ):
            raise RuntimeError(
                f"Cannot confirm pickup on compartment {compartment_id}: status={slot.status.value}"
            )

        dispensed_battery = slot.battery
        slot.battery = None
        slot.locked_by_reservation_id = None
        slot.status = SlotStatus.EMPTY
        slot.expected_return_reservation_id = reservation_id
        slot.expected_return_robot_id = robot_id
        return dispensed_battery

    def deposit_depleted_battery(
        self,
        station_id: str,
        compartment_id: str,
        reservation_id: str,
        robot_id: str,
        depleted_battery: Battery,
    ) -> Compartment:
        """Steps R3-R4: accept depleted battery into the reserved EMPTY slot -> CHARGING."""
        slot = self.get_compartment(station_id, compartment_id)
        if slot.status != SlotStatus.EMPTY:
            raise RuntimeError(
                f"Compartment {compartment_id} is not EMPTY (status={slot.status.value})"
            )
        if (
            slot.expected_return_reservation_id != reservation_id
            or slot.expected_return_robot_id != robot_id
        ):
            raise RuntimeError(
                f"Compartment {compartment_id} is not reserved for return by {robot_id}/{reservation_id}"
            )

        slot.battery = depleted_battery
        slot.status = SlotStatus.CHARGING
        slot.expected_return_reservation_id = None
        slot.expected_return_robot_id = None
        return slot

    def complete_charging(
        self,
        station_id: str,
        compartment_id: str,
        *,
        charged_soc: float = 100.0,
        cooled_temp: float = 30.0,
    ) -> Compartment:
        """Transition a CHARGING slot back to AVAILABLE after recharge completes."""
        slot = self.get_compartment(station_id, compartment_id)
        if slot.status != SlotStatus.CHARGING or slot.battery is None:
            raise RuntimeError(
                f"Compartment {compartment_id} is not CHARGING (status={slot.status.value})"
            )
        slot.battery.soc = charged_soc
        slot.battery.temperature = cooled_temp
        slot.battery.cycle_count += 1
        slot.status = SlotStatus.AVAILABLE
        return slot

    def snapshot(self) -> dict[str, Any]:
        """Return a JSON-serializable snapshot of all stations and slot counts."""
        summary: dict[str, Any] = {"stations": {}}
        for sid, station in self.stations.items():
            counts: dict[str, int] = {}
            for slot in station.compartments.values():
                counts[slot.status.value] = counts.get(slot.status.value, 0) + 1
            summary["stations"][sid] = {
                "name": station.name,
                "access_node": station.access_node,
                "online": station.online,
                "counts": counts,
                "compartments": [c.to_dict() for c in station.compartments.values()],
            }
        return summary
