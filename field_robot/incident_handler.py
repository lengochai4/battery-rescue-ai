"""Incident creation, deduplication, and reporting to Dispatcher."""

from __future__ import annotations

import hashlib
from typing import Optional

from shared.enums import IncidentType, Severity
from shared.messages import DispatcherPort, IncidentReport, RobotFailure
from shared.models import Robot


class IncidentHandler:
    """Builds and deduplicates incident and failure reports."""

    def __init__(self, dispatcher_port: DispatcherPort) -> None:
        self._dispatcher = dispatcher_port
        self._reported_keys: set[str] = set()
        self._reported_history: list[IncidentReport] = []

    @property
    def reported_history(self) -> list[IncidentReport]:
        return list(self._reported_history)

    @staticmethod
    def build_incident_id(
        mission_id: str,
        route_version: int,
        incident_type: IncidentType,
        edge: Optional[tuple[str, str]],
        current_node: str,
    ) -> str:
        """Create a deterministic incident ID so repeated ticks do not duplicate reports."""
        edge_part = f"{edge[0]}-{edge[1]}" if edge else current_node
        raw = f"{mission_id}:{route_version}:{incident_type.value}:{edge_part}"
        digest = hashlib.sha1(raw.encode("utf-8")).hexdigest()[:8].upper()
        return f"INC-{digest}"

    def report_incident(
        self,
        robot: Robot,
        mission_id: str,
        incident_type: IncidentType,
        severity: Severity = Severity.HIGH,
        blocked_edge: Optional[tuple[str, str]] = None,
        description: str = "",
        robot_operational: bool = True,
    ) -> Optional[IncidentReport]:
        """Send IncidentReport once per unique incident; returns None if deduplicated."""
        incident_id = self.build_incident_id(
            mission_id=mission_id,
            route_version=robot.route_version,
            incident_type=incident_type,
            edge=blocked_edge,
            current_node=robot.position,
        )
        if incident_id in self._reported_keys:
            return None

        report = IncidentReport(
            incident_id=incident_id,
            mission_id=mission_id,
            robot_id=robot.robot_id,
            incident_type=incident_type.value,
            severity=severity.value,
            current_node=robot.position,
            blocked_edge=list(blocked_edge) if blocked_edge else None,
            description=description or f"{incident_type.value} detected at {robot.position}",
            robot_operational=robot_operational,
            carried_battery_id=robot.carried_battery_id,
            route_version=robot.route_version,
        )
        self._reported_keys.add(incident_id)
        self._reported_history.append(report)
        self._dispatcher.send_incident_report(report.to_dict())
        return report

    def report_failure(
        self,
        robot: Robot,
        mission_id: str,
        reason: str,
    ) -> RobotFailure:
        """Send RobotFailure to Dispatcher including carried_battery_id."""
        failure = RobotFailure(
            mission_id=mission_id,
            robot_id=robot.robot_id,
            current_node=robot.position,
            reason=reason,
            carried_battery_id=robot.carried_battery_id,
            robot_operational=False,
        )
        self._dispatcher.send_robot_failure(failure.to_dict())
        return failure
