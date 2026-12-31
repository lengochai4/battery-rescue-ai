"""Telemetry emitter for Field Robot Agent."""

from __future__ import annotations

from shared.messages import DispatcherPort, TelemetryMessage
from shared.models import Robot


class TelemetryPublisher:
    """Publishes robot position, state, energy, mission, and route version."""

    def __init__(self, dispatcher_port: DispatcherPort) -> None:
        self._dispatcher = dispatcher_port

    def publish(self, robot: Robot) -> TelemetryMessage:
        """Build and send a telemetry snapshot for the given robot."""
        msg = TelemetryMessage(
            robot_id=robot.robot_id,
            position=robot.position,
            energy_level=robot.energy_level,
            status=robot.status.value,
            mission_id=robot.current_mission_id,
            route_version=robot.route_version,
            carried_battery_id=robot.carried_battery_id,
        )
        self._dispatcher.send_robot_status(msg.to_dict())
        return msg
