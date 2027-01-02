"""Message schemas and port protocols for inter-agent communication."""

from __future__ import annotations

import uuid
from dataclasses import asdict, dataclass, field
from datetime import datetime, timezone
from typing import Any, Optional, Protocol

from shared.enums import IncidentType, MessageType, Severity


def utc_now_iso() -> str:
    """Return current UTC timestamp in ISO-8601 format."""
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def new_message_id(prefix: str = "MSG") -> str:
    """Generate a unique message identifier."""
    return f"{prefix}-{uuid.uuid4().hex[:8].upper()}"


@dataclass
class BaseMessage:
    message_id: str = field(default_factory=lambda: new_message_id("MSG"))
    message_type: str = ""
    timestamp: str = field(default_factory=utc_now_iso)

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass
class MissionAssignment(BaseMessage):
    mission_id: str = ""
    order_id: str = ""
    robot_id: str = ""
    station_id: str = ""
    customer_node: str = ""
    battery_id: Optional[str] = None
    route: list[str] = field(default_factory=list)
    route_version: int = 1
    reservation_id: Optional[str] = None
    compartment_id: Optional[str] = None
    require_battery_return: bool = False
    return_route: list[str] = field(default_factory=list)
    message_type: str = MessageType.MISSION_ASSIGNMENT.value


@dataclass
class MissionAccepted(BaseMessage):
    mission_id: str = ""
    robot_id: str = ""
    accepted: bool = True
    reason: Optional[str] = None
    message_type: str = MessageType.MISSION_ACCEPTED.value


@dataclass
class MissionRejected(BaseMessage):
    mission_id: str = ""
    robot_id: str = ""
    accepted: bool = False
    reason: str = ""
    message_type: str = MessageType.MISSION_REJECTED.value


@dataclass
class PickupRequest(BaseMessage):
    mission_id: str = ""
    order_id: str = ""
    robot_id: str = ""
    station_id: str = ""
    reservation_id: Optional[str] = None
    battery_id: Optional[str] = None
    credential_ref: str = ""
    message_type: str = MessageType.PICKUP_REQUEST.value


@dataclass
class PickupConfirmation(BaseMessage):
    mission_id: str = ""
    robot_id: str = ""
    reservation_id: Optional[str] = None
    battery_id: Optional[str] = None
    success: bool = False
    reason: Optional[str] = None
    message_type: str = MessageType.PICKUP_CONFIRMED.value


@dataclass
class IncidentReport(BaseMessage):
    incident_id: str = ""
    mission_id: str = ""
    robot_id: str = ""
    incident_type: str = IncidentType.ROAD_BLOCKED.value
    severity: str = Severity.HIGH.value
    current_node: str = ""
    blocked_edge: Optional[list[str]] = None
    description: str = ""
    robot_operational: bool = True
    carried_battery_id: Optional[str] = None
    route_version: int = 0
    message_type: str = MessageType.INCIDENT_REPORT.value


@dataclass
class RouteUpdate(BaseMessage):
    mission_id: str = ""
    robot_id: str = ""
    route: list[str] = field(default_factory=list)
    route_version: int = 0
    reason: Optional[str] = None
    message_type: str = MessageType.ROUTE_UPDATE.value


@dataclass
class RouteUpdateRejected(BaseMessage):
    mission_id: str = ""
    robot_id: str = ""
    route_version: int = 0
    reason: str = ""
    message_type: str = MessageType.ROUTE_UPDATE_REJECTED.value


@dataclass
class RobotFailure(BaseMessage):
    mission_id: str = ""
    robot_id: str = ""
    current_node: str = ""
    reason: str = ""
    carried_battery_id: Optional[str] = None
    robot_operational: bool = False
    message_type: str = MessageType.ROBOT_FAILURE.value


@dataclass
class DeliveryConfirmation(BaseMessage):
    mission_id: str = ""
    order_id: str = ""
    robot_id: str = ""
    battery_id: Optional[str] = None
    customer_node: str = ""
    success: bool = True
    delivered_at: str = field(default_factory=utc_now_iso)
    message_type: str = MessageType.DELIVERY_CONFIRMATION.value


@dataclass
class BatteryReturnRequest(BaseMessage):
    mission_id: str = ""
    reservation_id: Optional[str] = None
    station_id: str = ""
    robot_id: str = ""
    compartment_id: Optional[str] = None
    depleted_battery_id: Optional[str] = None
    message_type: str = MessageType.BATTERY_RETURN_REQUEST.value


@dataclass
class BatteryReturnConfirmation(BaseMessage):
    mission_id: str = ""
    reservation_id: Optional[str] = None
    station_id: str = ""
    robot_id: str = ""
    compartment_id: Optional[str] = None
    success: bool = False
    reason: Optional[str] = None
    message_type: str = MessageType.BATTERY_RETURN_CONFIRMED.value


@dataclass
class TelemetryMessage(BaseMessage):
    robot_id: str = ""
    position: str = ""
    energy_level: float = 0.0
    status: str = ""
    mission_id: Optional[str] = None
    route_version: int = 0
    carried_battery_id: Optional[str] = None
    message_type: str = MessageType.TELEMETRY.value


class DispatcherPort(Protocol):
    """Port interface for sending messages from Field Robot to Dispatcher."""

    def send_incident_report(self, report: dict[str, Any]) -> None: ...
    def send_robot_status(self, status: dict[str, Any]) -> None: ...
    def send_delivery_confirmation(self, confirmation: dict[str, Any]) -> None: ...
    def send_robot_failure(self, failure: dict[str, Any]) -> None: ...


class SwapStationPort(Protocol):
    """Port interface for requesting battery pickup from Swap Station."""

    def request_pickup(self, request: dict[str, Any]) -> dict[str, Any]: ...
