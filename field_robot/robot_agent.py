"""FieldRobotAgent: state machine, mission validation, navigation, and incident flow."""

from __future__ import annotations

from typing import Any, Optional, Union

from field_robot.environment_monitor import EnvironmentMonitor
from field_robot.incident_handler import IncidentHandler
from field_robot.mission_executor import MissionExecutor, transition_state
from field_robot.navigation import Navigator
from field_robot.telemetry import TelemetryPublisher
from shared.enums import ErrorCode, IncidentType, MissionStatus, RobotStatus, Severity
from shared.messages import (
    DispatcherPort,
    MissionAccepted,
    MissionAssignment,
    MissionRejected,
    RouteUpdate,
    RouteUpdateRejected,
    SwapStationPort,
)
from shared.models import Mission, Robot

REQUIRED_MISSION_FIELDS = (
    "mission_id",
    "order_id",
    "robot_id",
    "station_id",
    "customer_node",
    "route",
    "route_version",
)


class FieldRobotAgent:
    """Autonomous simulated field robot executing Dispatcher-assigned missions."""

    def __init__(
        self,
        robot: Robot,
        dispatcher_port: DispatcherPort,
        swap_port: SwapStationPort,
        navigator: Navigator,
        env_monitor: EnvironmentMonitor,
        credential_ref: str = "TEST-CREDENTIAL-001",
    ) -> None:
        self.robot = robot
        self.dispatcher = dispatcher_port
        self.swap = swap_port
        self.navigator = navigator
        self.env_monitor = env_monitor
        self.incident_handler = IncidentHandler(dispatcher_port)
        self.telemetry = TelemetryPublisher(dispatcher_port)
        self.executor = MissionExecutor(
            dispatcher_port=dispatcher_port,
            swap_port=swap_port,
            credential_ref=credential_ref,
        )
        self.current_mission: Optional[Mission] = None
        self._processed_message_ids: set[str] = set()
        self._pickup_completed: bool = False
        self._delivery_completed: bool = False

    def assign_mission(self, mission_data: Union[dict[str, Any], MissionAssignment]) -> dict[str, Any]:
        """Validate and accept/reject a MissionAssignment from Dispatcher."""
        data = mission_data.to_dict() if isinstance(mission_data, MissionAssignment) else dict(mission_data)
        msg_id = data.get("message_id")
        if msg_id and msg_id in self._processed_message_ids:
            return MissionAccepted(
                mission_id=str(data.get("mission_id", "")),
                robot_id=self.robot.robot_id,
                accepted=True,
                reason="DUPLICATE_MESSAGE_IDEMPOTENT",
            ).to_dict()

        for field_name in REQUIRED_MISSION_FIELDS:
            val = data.get(field_name)
            if val is None or (isinstance(val, str) and not val.strip()):
                return self._reject_mission(
                    data.get("mission_id", ""),
                    f"{ErrorCode.INVALID_MISSION.value}: Missing field {field_name}",
                )

        if data["robot_id"] != self.robot.robot_id:
            return self._reject_mission(data["mission_id"], ErrorCode.WRONG_ROBOT.value)

        if self.robot.status != RobotStatus.IDLE:
            return self._reject_mission(data["mission_id"], ErrorCode.ROBOT_BUSY.value)

        route_version = int(data["route_version"])
        if route_version < 1:
            return self._reject_mission(
                data["mission_id"],
                f"{ErrorCode.INVALID_MISSION.value}: route_version must be >= 1",
            )

        valid_route, route_err = self.navigator.validate_route(
            data["route"], start_node=self.robot.position
        )
        if not valid_route:
            return self._reject_mission(
                data["mission_id"], f"{ErrorCode.INVALID_ROUTE.value}: {route_err}"
            )

        mission = Mission(
            mission_id=data["mission_id"],
            order_id=data["order_id"],
            robot_id=data["robot_id"],
            station_id=data["station_id"],
            customer_node=data["customer_node"],
            battery_id=data.get("battery_id"),
            route=list(data["route"]),
            route_version=route_version,
            status=MissionStatus.ASSIGNED,
            reservation_id=data.get("reservation_id"),
            compartment_id=data.get("compartment_id"),
            require_battery_return=bool(data.get("require_battery_return", False)),
            return_route=list(data.get("return_route", [])),
        )
        self.current_mission = mission
        self._pickup_completed = False
        self._delivery_completed = False
        self.robot.current_mission_id = mission.mission_id
        self.robot.route_version = mission.route_version
        self.navigator.set_route(mission.route, robot=self.robot)
        transition_state(self.robot, RobotStatus.ASSIGNED)
        if msg_id:
            self._processed_message_ids.add(msg_id)
        self.telemetry.publish(self.robot)

        return MissionAccepted(
            mission_id=mission.mission_id,
            robot_id=self.robot.robot_id,
            accepted=True,
        ).to_dict()

    def _reject_mission(self, mission_id: str, reason: str) -> dict[str, Any]:
        return MissionRejected(
            mission_id=mission_id,
            robot_id=self.robot.robot_id,
            accepted=False,
            reason=reason,
        ).to_dict()

    def receive_route_update(self, update_data: Union[dict[str, Any], RouteUpdate]) -> dict[str, Any]:
        """Validate version and apply a RouteUpdate from Dispatcher."""
        data = update_data.to_dict() if isinstance(update_data, RouteUpdate) else dict(update_data)
        mission_id = str(data.get("mission_id", ""))
        new_version = int(data.get("route_version", 0))

        if self.current_mission is None or mission_id != self.current_mission.mission_id:
            return RouteUpdateRejected(
                mission_id=mission_id,
                robot_id=self.robot.robot_id,
                route_version=new_version,
                reason=ErrorCode.INVALID_MISSION.value,
            ).to_dict()

        if data.get("robot_id") and data.get("robot_id") != self.robot.robot_id:
            return RouteUpdateRejected(
                mission_id=mission_id,
                robot_id=self.robot.robot_id,
                route_version=new_version,
                reason=ErrorCode.WRONG_ROBOT.value,
            ).to_dict()

        if new_version <= self.robot.route_version:
            return RouteUpdateRejected(
                mission_id=mission_id,
                robot_id=self.robot.robot_id,
                route_version=new_version,
                reason=ErrorCode.STALE_ROUTE_VERSION.value,
            ).to_dict()

        new_route = data.get("route", [])
        valid, err = self.navigator.validate_route(new_route, start_node=self.robot.position)
        if not valid:
            return RouteUpdateRejected(
                mission_id=mission_id,
                robot_id=self.robot.robot_id,
                route_version=new_version,
                reason=f"{ErrorCode.INVALID_ROUTE.value}: {err}",
            ).to_dict()

        self.current_mission.route = list(new_route)
        self.current_mission.route_version = new_version
        self.robot.route_version = new_version
        self.navigator.set_route(new_route, robot=self.robot)

        if self.robot.status in (RobotStatus.BLOCKED, RobotStatus.WAITING_FOR_ROUTE):
            if self._delivery_completed:
                target_state = RobotStatus.RETURNING_TO_STATION
            elif self._pickup_completed:
                target_state = RobotStatus.MOVING_TO_CUSTOMER
            else:
                target_state = RobotStatus.MOVING_TO_STATION
            transition_state(self.robot, target_state)

        self.telemetry.publish(self.robot)
        return {
            "accepted": True,
            "mission_id": mission_id,
            "robot_id": self.robot.robot_id,
            "route_version": new_version,
            "reason": None,
        }

    def trigger_failure(self, reason: str = "MOTOR_FAILURE") -> dict[str, Any]:
        """Transition robot to FAILED and emit RobotFailure with carried_battery_id."""
        mission_id = self.current_mission.mission_id if self.current_mission else ""
        if self.current_mission is not None:
            self.current_mission.status = MissionStatus.FAILED
        transition_state(self.robot, RobotStatus.FAILED)
        failure = self.incident_handler.report_failure(
            robot=self.robot,
            mission_id=mission_id,
            reason=reason,
        )
        self.telemetry.publish(self.robot)
        return failure.to_dict()

    def cancel_mission(self, mission_id: str, reason: str = "MISSION_CANCELLED") -> dict[str, Any]:
        """Cancel an active mission when commanded by Dispatcher."""
        if self.current_mission is None or self.current_mission.mission_id != mission_id:
            return {"cancelled": False, "reason": ErrorCode.INVALID_MISSION.value}
        if self.robot.status in (RobotStatus.COMPLETED, RobotStatus.FAILED, RobotStatus.CANCELLED):
            return {"cancelled": False, "reason": ErrorCode.INVALID_STATE_TRANSITION.value}

        self.current_mission.status = MissionStatus.CANCELLED
        transition_state(self.robot, RobotStatus.CANCELLED)
        self.telemetry.publish(self.robot)
        return {"cancelled": True, "mission_id": mission_id, "reason": reason}

    def reset_to_idle(self) -> None:
        """Reset a COMPLETED or CANCELLED robot back to IDLE for a new mission."""
        if self.robot.status in (RobotStatus.COMPLETED, RobotStatus.CANCELLED):
            transition_state(self.robot, RobotStatus.IDLE)
            self.current_mission = None
            self.robot.current_mission_id = None
            self.robot.current_route = []
            self.robot.current_node_index = 0
            self._pickup_completed = False
            self._delivery_completed = False
            self.telemetry.publish(self.robot)

    def tick(self) -> RobotStatus:
        """Advance robot execution by one simulation tick."""
        if self.current_mission is None:
            return self.robot.status

        if self.robot.status == RobotStatus.ASSIGNED:
            self.current_mission.status = MissionStatus.IN_PROGRESS
            transition_state(self.robot, RobotStatus.MOVING_TO_STATION)
            self.telemetry.publish(self.robot)
            return self.robot.status

        if self.robot.status == RobotStatus.MOVING_TO_STATION:
            if self.robot.position == self.current_mission.station_id:
                transition_state(self.robot, RobotStatus.WAITING_FOR_PICKUP)
                self.telemetry.publish(self.robot)
                return self.robot.status
            self._step_navigation()
            if (
                self.robot.status == RobotStatus.MOVING_TO_STATION
                and self.robot.position == self.current_mission.station_id
            ):
                transition_state(self.robot, RobotStatus.WAITING_FOR_PICKUP)
            self.telemetry.publish(self.robot)
            return self.robot.status

        if self.robot.status == RobotStatus.WAITING_FOR_PICKUP:
            ok, _ = self.executor.execute_pickup(self.robot, self.current_mission)
            if ok:
                self._pickup_completed = True
            self.telemetry.publish(self.robot)
            return self.robot.status

        if self.robot.status == RobotStatus.MOVING_TO_CUSTOMER:
            if self.robot.position == self.current_mission.customer_node:
                self._finish_customer_delivery()
                self.telemetry.publish(self.robot)
                return self.robot.status
            if self.navigator.is_at_destination(self.robot):
                # Route ended at station; wait for Dispatcher RouteUpdate to customer
                transition_state(self.robot, RobotStatus.BLOCKED)
                transition_state(self.robot, RobotStatus.WAITING_FOR_ROUTE)
                self.incident_handler.report_incident(
                    robot=self.robot,
                    mission_id=self.current_mission.mission_id,
                    incident_type=IncidentType.OBSTACLE,
                    severity=Severity.MEDIUM,
                    description="Route ended before reaching customer; awaiting RouteUpdate",
                )
                self.telemetry.publish(self.robot)
                return self.robot.status

            self._step_navigation()
            if (
                self.robot.status == RobotStatus.MOVING_TO_CUSTOMER
                and self.robot.position == self.current_mission.customer_node
            ):
                self._finish_customer_delivery()
            self.telemetry.publish(self.robot)
            return self.robot.status

        if self.robot.status == RobotStatus.RETURNING_TO_STATION:
            if self.robot.position == self.current_mission.station_id:
                self.executor.execute_battery_return(self.robot, self.current_mission)
                self.telemetry.publish(self.robot)
                return self.robot.status
            if self.navigator.is_at_destination(self.robot):
                transition_state(self.robot, RobotStatus.BLOCKED)
                transition_state(self.robot, RobotStatus.WAITING_FOR_ROUTE)
                self.incident_handler.report_incident(
                    robot=self.robot,
                    mission_id=self.current_mission.mission_id,
                    incident_type=IncidentType.OBSTACLE,
                    severity=Severity.MEDIUM,
                    description="Awaiting RouteUpdate to return depleted battery to station",
                )
                self.telemetry.publish(self.robot)
                return self.robot.status

            self._step_navigation()
            if (
                self.robot.status == RobotStatus.RETURNING_TO_STATION
                and self.robot.position == self.current_mission.station_id
            ):
                self.executor.execute_battery_return(self.robot, self.current_mission)
            self.telemetry.publish(self.robot)
            return self.robot.status

        return self.robot.status

    def _finish_customer_delivery(self) -> None:
        assert self.current_mission is not None
        ok_del, _ = self.executor.execute_delivery(self.robot, self.current_mission)
        if ok_del and self.current_mission.require_battery_return:
            self._delivery_completed = True
            if self.current_mission.return_route:
                valid, _ = self.navigator.validate_route(
                    self.current_mission.return_route,
                    start_node=self.robot.position,
                )
                if valid:
                    self.navigator.set_route(self.current_mission.return_route, robot=self.robot)

    def _step_navigation(self) -> None:
        assert self.current_mission is not None
        res = self.navigator.step(self.robot, self.env_monitor)

        if res.blocked:
            transition_state(self.robot, RobotStatus.BLOCKED)
            transition_state(self.robot, RobotStatus.WAITING_FOR_ROUTE)
            self.incident_handler.report_incident(
                robot=self.robot,
                mission_id=self.current_mission.mission_id,
                incident_type=res.incident_type or IncidentType.ROAD_BLOCKED,
                severity=Severity.HIGH,
                blocked_edge=res.edge,
                description=res.description or "Road edge blocked",
                robot_operational=True,
            )
            return

        if res.insufficient_energy:
            self.trigger_failure(reason=ErrorCode.INSUFFICIENT_ENERGY.value)
            return

        if res.low_energy_warning:
            self.incident_handler.report_incident(
                robot=self.robot,
                mission_id=self.current_mission.mission_id,
                incident_type=IncidentType.LOW_ENERGY,
                severity=Severity.MEDIUM,
                blocked_edge=res.edge,
                description=f"Low energy warning: {self.robot.energy_level:.2f}",
                robot_operational=True,
            )
