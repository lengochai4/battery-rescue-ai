"""Data models, enums, error codes, and response payloads for Swap Station Agent.

Pure Python (standard library only, no Webots or Flask dependencies).
"""

from __future__ import annotations

from dataclasses import asdict, dataclass, field
from enum import Enum
from typing import Any


class BatteryType(str, Enum):
    """Supported standardized EV battery packs across third-party swap depots."""

    LFP_48V = "LFP_48V"
    NMC_60V = "NMC_60V"
    NMC_72V = "NMC_72V"


class SlotStatus(str, Enum):
    """Lifecycle states of a physical battery compartment inside a swap station."""

    AVAILABLE = "AVAILABLE"
    RESERVED_LOCKED = "RESERVED_LOCKED"
    UNLOCKED = "UNLOCKED"
    EMPTY = "EMPTY"
    CHARGING = "CHARGING"
    FAULTY = "FAULTY"


class ReservationStatus(str, Enum):
    """Lifecycle states of a battery reservation."""

    ACTIVE = "ACTIVE"
    AWAITING_RETURN = "AWAITING_RETURN"
    COMPLETED = "COMPLETED"
    EXPIRED = "EXPIRED"
    CANCELLED = "CANCELLED"


class SwapErrorCode(str, Enum):
    """Standardized error codes shared across Swap Station, Dispatcher, and Robot agents."""

    INVALID_REQUEST = "INVALID_REQUEST"
    DUPLICATE_REQUEST_ID = "DUPLICATE_REQUEST_ID"
    NO_SUITABLE_BATTERY = "NO_SUITABLE_BATTERY"
    RESERVATION_NOT_FOUND = "RESERVATION_NOT_FOUND"
    RESERVATION_NOT_ACTIVE = "RESERVATION_NOT_ACTIVE"
    RESERVATION_EXPIRED = "RESERVATION_EXPIRED"
    WRONG_STATION = "WRONG_STATION"
    ROBOT_MISMATCH = "ROBOT_MISMATCH"
    INVALID_PIN = "INVALID_PIN"
    PIN_MAX_ATTEMPTS_EXCEEDED = "PIN_MAX_ATTEMPTS_EXCEEDED"
    SLOT_STATE_ERROR = "SLOT_STATE_ERROR"
    INVALID_RETURN_STATE = "INVALID_RETURN_STATE"
    WRONG_COMPARTMENT = "WRONG_COMPARTMENT"


@dataclass
class Battery:
    """Represents a single swappable battery pack."""

    battery_id: str
    battery_type: BatteryType
    soc: float  # State of Charge (0.0 - 100.0 %)
    soh: float  # State of Health (0.0 - 100.0 %)
    temperature: float  # Celsius
    cycle_count: int = 0

    def to_dict(self) -> dict[str, Any]:
        return {
            "battery_id": self.battery_id,
            "battery_type": self.battery_type.value,
            "soc": self.soc,
            "soh": self.soh,
            "temperature": self.temperature,
            "cycle_count": self.cycle_count,
        }


@dataclass
class Compartment:
    """Represents a physical locking slot inside a swap station cabinet."""

    compartment_id: str
    station_id: str
    status: SlotStatus
    battery: Battery | None = None
    locked_by_reservation_id: str | None = None
    expected_return_reservation_id: str | None = None
    expected_return_robot_id: str | None = None

    def to_dict(self) -> dict[str, Any]:
        return {
            "compartment_id": self.compartment_id,
            "station_id": self.station_id,
            "status": self.status.value,
            "battery": self.battery.to_dict() if self.battery else None,
            "locked_by_reservation_id": self.locked_by_reservation_id,
            "expected_return_reservation_id": self.expected_return_reservation_id,
            "expected_return_robot_id": self.expected_return_robot_id,
        }


@dataclass
class SwapStation:
    """Represents one third-party battery depot from `core/map_data.json`."""

    station_id: str
    name: str
    x: float
    y: float
    access_node: str
    online: bool = True
    compartments: dict[str, Compartment] = field(default_factory=dict)

    def to_dict(self) -> dict[str, Any]:
        return {
            "station_id": self.station_id,
            "name": self.name,
            "x": self.x,
            "y": self.y,
            "access_node": self.access_node,
            "online": self.online,
            "compartments": [c.to_dict() for c in self.compartments.values()],
        }


@dataclass
class BatteryRequest:
    """Input payload sent by Dispatcher Agent at Step A (`Receive Battery Request`)."""

    request_id: str
    robot_id: str
    battery_type: BatteryType
    min_soc: float = 80.0
    min_soh: float = 80.0
    max_temp: float = 45.0
    target_coords: tuple[float, float] | None = None
    robot_coords: tuple[float, float] | None = None
    preferred_stations: list[str] = field(default_factory=list)
    excluded_stations: list[str] = field(default_factory=list)
    ttl_seconds: float = 300.0


@dataclass
class FlowStepLog:
    """Structured audit record for one visited flowchart node (`A..U` or `R1..R4`)."""

    node: str
    label: str
    detail: str
    timestamp: float

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass
class ConstraintEvaluation:
    """Detailed pass/fail record for one candidate compartment during CSP check (Step H)."""

    station_id: str
    compartment_id: str
    battery_id: str | None
    passed: bool
    violated_constraints: list[str] = field(default_factory=list)

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass
class Reservation:
    """Internal reservation record maintained by SwapStationAgent."""

    reservation_id: str
    request_id: str
    robot_id: str
    station_id: str
    access_node: str
    compartment_id: str
    battery_id: str
    battery_type: BatteryType
    pickup_pin: str
    created_at: float
    expires_at: float
    status: ReservationStatus = ReservationStatus.ACTIVE
    max_attempts: int = 3
    failed_attempts: int = 0
    picked_up_at: float | None = None
    returned_at: float | None = None
    returned_battery_id: str | None = None

    def to_ticket(self) -> "ReservationTicket":
        return ReservationTicket(
            reservation_id=self.reservation_id,
            request_id=self.request_id,
            robot_id=self.robot_id,
            station_id=self.station_id,
            access_node=self.access_node,
            compartment_id=self.compartment_id,
            battery_id=self.battery_id,
            battery_type=self.battery_type,
            pickup_pin=self.pickup_pin,
            expires_at=self.expires_at,
        )


@dataclass
class ReservationTicket:
    """Payload returned to Dispatcher Agent at Step M (`Send Reservation to Dispatcher`)."""

    reservation_id: str
    request_id: str
    robot_id: str
    station_id: str
    access_node: str
    compartment_id: str
    battery_id: str
    battery_type: BatteryType
    pickup_pin: str
    expires_at: float

    def to_dict(self) -> dict[str, Any]:
        return {
            "reservation_id": self.reservation_id,
            "request_id": self.request_id,
            "robot_id": self.robot_id,
            "station_id": self.station_id,
            "access_node": self.access_node,
            "compartment_id": self.compartment_id,
            "battery_id": self.battery_id,
            "battery_type": self.battery_type.value,
            "pickup_pin": self.pickup_pin,
            "expires_at": self.expires_at,
        }


@dataclass
class ReservationResponse:
    """Full response returned by `handle_battery_request` (Phases A → M or G)."""

    ok: bool
    ticket: ReservationTicket | None = None
    error_code: SwapErrorCode | None = None
    message: str = ""
    checked_stations: list[str] = field(default_factory=list)
    csp_trace: list[ConstraintEvaluation] = field(default_factory=list)
    flow_trace: list[FlowStepLog] = field(default_factory=list)

    def to_dict(self) -> dict[str, Any]:
        return {
            "ok": self.ok,
            "ticket": self.ticket.to_dict() if self.ticket else None,
            "error_code": self.error_code.value if self.error_code else None,
            "message": self.message,
            "checked_stations": list(self.checked_stations),
            "csp_trace": [c.to_dict() for c in self.csp_trace],
            "flow_trace": [f.to_dict() for f in self.flow_trace],
        }


@dataclass
class PickupRequest:
    """Input payload sent by Robot Agent at Step N (`Receive Robot Pickup Request`)."""

    reservation_id: str
    station_id: str
    robot_id: str
    pin_code: str


@dataclass
class PickupResponse:
    """Response returned by `handle_robot_pickup` (Phases N → U or Q)."""

    ok: bool
    reservation_id: str
    station_id: str
    compartment_id: str | None = None
    battery: Battery | None = None
    slot_status_after: SlotStatus | None = None
    error_code: SwapErrorCode | None = None
    message: str = ""
    remaining_attempts: int | None = None
    flow_trace: list[FlowStepLog] = field(default_factory=list)

    def to_dict(self) -> dict[str, Any]:
        return {
            "ok": self.ok,
            "reservation_id": self.reservation_id,
            "station_id": self.station_id,
            "compartment_id": self.compartment_id,
            "battery": self.battery.to_dict() if self.battery else None,
            "slot_status_after": self.slot_status_after.value
            if self.slot_status_after
            else None,
            "error_code": self.error_code.value if self.error_code else None,
            "message": self.message,
            "remaining_attempts": self.remaining_attempts,
            "flow_trace": [f.to_dict() for f in self.flow_trace],
        }


@dataclass
class BatteryReturnRequest:
    """Payload sent when Robot returns customer's depleted battery to the reserved EMPTY slot."""

    reservation_id: str
    station_id: str
    robot_id: str
    compartment_id: str
    depleted_battery: Battery


@dataclass
class BatteryReturnResponse:
    """Response returned by `handle_depleted_battery_return` (Phases R1 → R4)."""

    ok: bool
    reservation_id: str
    station_id: str
    compartment_id: str
    slot_status_after: SlotStatus | None = None
    error_code: SwapErrorCode | None = None
    message: str = ""
    flow_trace: list[FlowStepLog] = field(default_factory=list)

    def to_dict(self) -> dict[str, Any]:
        return {
            "ok": self.ok,
            "reservation_id": self.reservation_id,
            "station_id": self.station_id,
            "compartment_id": self.compartment_id,
            "slot_status_after": self.slot_status_after.value
            if self.slot_status_after
            else None,
            "error_code": self.error_code.value if self.error_code else None,
            "message": self.message,
            "flow_trace": [f.to_dict() for f in self.flow_trace],
        }
