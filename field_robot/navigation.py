"""Graph navigation, route validation, and step-by-step movement."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Optional

from field_robot.environment_monitor import EnvironmentMonitor
from shared.enums import EdgeState, ErrorCode, IncidentType
from shared.models import Robot


@dataclass(frozen=True)
class NavigationStepResult:
    """Outcome of a single navigation tick."""

    moved: bool = False
    arrived: bool = False
    blocked: bool = False
    insufficient_energy: bool = False
    low_energy_warning: bool = False
    traffic_jam_detected: bool = False
    incident_type: Optional[IncidentType] = None
    edge: Optional[tuple[str, str]] = None
    description: Optional[str] = None
    error_code: Optional[ErrorCode] = None


class Navigator:
    """Validates routes and moves a robot along the weighted city graph."""

    def __init__(
        self,
        graph: dict[str, dict[str, float]],
        energy_cost_per_distance: float = 0.5,
        low_energy_threshold: float = 20.0,
    ) -> None:
        self._graph = graph
        self._energy_cost_per_distance = energy_cost_per_distance
        self._low_energy_threshold = low_energy_threshold
        self._route: list[str] = []

    @property
    def route(self) -> list[str]:
        return list(self._route)

    def validate_route(
        self, route: list[str], start_node: Optional[str] = None
    ) -> tuple[bool, Optional[str]]:
        """Validate that route is non-empty, all nodes/edges exist, and start matches."""
        if not isinstance(route, list) or len(route) == 0:
            return False, "Route must be a non-empty list"

        for node in route:
            if not isinstance(node, str) or node not in self._graph:
                return False, f"Unknown node in route: {node}"

        if start_node is not None and route[0] != start_node:
            return False, f"Route must start at current position {start_node}, got {route[0]}"

        for idx in range(len(route) - 1):
            u, v = route[idx], route[idx + 1]
            if v not in self._graph.get(u, {}):
                return False, f"No edge between {u} and {v}"

        return True, None

    def set_route(self, route: list[str], robot: Optional[Robot] = None) -> None:
        """Set active route and reset node index."""
        self._route = list(route)
        if robot is not None:
            robot.current_route = list(route)
            robot.current_node_index = 0
            robot.touch()

    def is_at_destination(self, robot: Robot) -> bool:
        """Return True if robot is at the last node of the current route."""
        if not self._route:
            return False
        return robot.current_node_index >= len(self._route) - 1

    def next_node(self, robot: Robot) -> Optional[str]:
        """Return the next node on the route, or None if at destination."""
        if not self._route or self.is_at_destination(robot):
            return None
        return self._route[robot.current_node_index + 1]

    def step(self, robot: Robot, env_monitor: EnvironmentMonitor) -> NavigationStepResult:
        """Execute one navigation tick along the active route."""
        if not self._route:
            return NavigationStepResult(
                moved=False,
                error_code=ErrorCode.INVALID_ROUTE,
                description="No active route",
            )

        if self.is_at_destination(robot):
            return NavigationStepResult(moved=False, arrived=True)

        u = self._route[robot.current_node_index]
        v = self._route[robot.current_node_index + 1]

        if v not in self._graph.get(u, {}):
            return NavigationStepResult(
                moved=False,
                blocked=True,
                incident_type=IncidentType.ROAD_BLOCKED,
                edge=(u, v),
                error_code=ErrorCode.INVALID_ROUTE,
                description=f"Edge ({u}, {v}) not found in graph",
            )

        edge_status = env_monitor.check_edge(u, v)
        if edge_status.state == EdgeState.BLOCKED:
            return NavigationStepResult(
                moved=False,
                blocked=True,
                incident_type=edge_status.incident_type or IncidentType.ROAD_BLOCKED,
                edge=(u, v),
                description=edge_status.description or f"Edge ({u}, {v}) is blocked",
            )

        energy_cost = (
            edge_status.weight * self._energy_cost_per_distance * edge_status.traffic_factor
        )
        if robot.energy_level < energy_cost:
            return NavigationStepResult(
                moved=False,
                insufficient_energy=True,
                incident_type=IncidentType.LOW_ENERGY,
                edge=(u, v),
                error_code=ErrorCode.INSUFFICIENT_ENERGY,
                description=f"Insufficient energy ({robot.energy_level:.2f} < {energy_cost:.2f})",
            )

        robot.current_node_index += 1
        robot.position = v
        robot.energy_level = round(max(0.0, robot.energy_level - energy_cost), 4)
        robot.touch()

        arrived = self.is_at_destination(robot)
        low_energy = robot.energy_level <= self._low_energy_threshold
        traffic_jam = edge_status.traffic_factor > 1.0

        return NavigationStepResult(
            moved=True,
            arrived=arrived,
            low_energy_warning=low_energy,
            traffic_jam_detected=traffic_jam,
            incident_type=edge_status.incident_type if traffic_jam else None,
            edge=(u, v),
            description=edge_status.description if traffic_jam else None,
        )
