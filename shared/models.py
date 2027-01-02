"""Core domain models shared across agents."""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime, timezone
from typing import Optional

from shared.enums import EdgeState, IncidentType, MissionStatus, RobotStatus


def _utc_now() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


@dataclass
class Robot:
    """Represents a field robot's runtime state."""

    robot_id: str
    position: str
    energy_level: float = 100.0
    status: RobotStatus = RobotStatus.IDLE
    current_mission_id: Optional[str] = None
    current_route: list[str] = field(default_factory=list)
    route_version: int = 0
    current_node_index: int = 0
    carried_battery_id: Optional[str] = None
    last_updated_at: str = field(default_factory=_utc_now)

    def touch(self) -> None:
        self.last_updated_at = _utc_now()


@dataclass
class Mission:
    """Represents a battery delivery mission assigned to a field robot."""

    mission_id: str
    order_id: str
    robot_id: str
    station_id: str
    customer_node: str
    battery_id: Optional[str]
    route: list[str]
    route_version: int = 1
    status: MissionStatus = MissionStatus.ASSIGNED
    reservation_id: Optional[str] = None
    compartment_id: Optional[str] = None
    require_battery_return: bool = False
    return_route: list[str] = field(default_factory=list)


@dataclass
class EdgeStatus:
    """Represents a road segment's current traversal state."""

    u: str
    v: str
    weight: float
    state: EdgeState = EdgeState.OPEN
    traffic_factor: float = 1.0
    incident_type: Optional[IncidentType] = None
    description: Optional[str] = None
