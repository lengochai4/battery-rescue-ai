"""Mock Dispatcher for standalone Field Robot Agent testing and demo."""

from __future__ import annotations

from typing import Any, Optional

from field_robot.robot_manager import RobotManager
from shared.enums import IncidentType, RobotStatus
from shared.messages import RouteUpdate
from simulation.city_map import find_shortest_path


class MockDispatcher:
    """Simulates Dispatcher responses to incidents, telemetry, deliveries, and failures."""

    def __init__(
        self,
        graph: dict[str, dict[str, float]],
        robot_manager: Optional[RobotManager] = None,
    ) -> None:
        self._graph = graph
        self._robot_manager = robot_manager
        self.blocked_edges: set[tuple[str, str]] = set()
        self.incidents: list[dict[str, Any]] = []
        self.telemetry: list[dict[str, Any]] = []
        self.deliveries: list[dict[str, Any]] = []
        self.failures: list[dict[str, Any]] = []
        self.mission_targets: dict[str, tuple[str, str]] = {}

    def register_mission_targets(self, mission_id: str, station_id: str, customer_node: str) -> None:
        self.mission_targets[mission_id] = (station_id, customer_node)

    def handle_incident(self, report: dict[str, Any]) -> None:
        self.incidents.append(report)
        blocked = report.get("blocked_edge")
        if blocked and len(blocked) == 2:
            self.blocked_edges.add((blocked[0], blocked[1]))

        if self._robot_manager is None:
            return

        robot_id = report.get("robot_id", "")
        mission_id = report.get("mission_id", "")
        current_node = report.get("current_node", "")
        route_version = int(report.get("route_version", 1))
        incident_type = report.get("incident_type", "")

        if incident_type == IncidentType.LOW_ENERGY.value:
            return

        if mission_id not in self.mission_targets:
            return

        station_id, customer_node = self.mission_targets[mission_id]
        agent = self._robot_manager.get(robot_id)
        if agent.robot.status == RobotStatus.RETURNING_TO_STATION or agent._delivery_completed:
            target = station_id
        elif agent.robot.carried_battery_id:
            target = customer_node
        else:
            target = station_id

        new_route = find_shortest_path(
            self._graph,
            start=current_node,
            goal=target,
            blocked_edges=self.blocked_edges,
        )
        if new_route:
            update = RouteUpdate(
                mission_id=mission_id,
                robot_id=robot_id,
                route=new_route,
                route_version=route_version + 1,
                reason=incident_type,
            )
            self._robot_manager.receive_route_update(update)

    def handle_status(self, status: dict[str, Any]) -> None:
        self.telemetry.append(status)

    def handle_delivery(self, confirmation: dict[str, Any]) -> None:
        self.deliveries.append(confirmation)

    def handle_failure(self, failure: dict[str, Any]) -> None:
        self.failures.append(failure)
