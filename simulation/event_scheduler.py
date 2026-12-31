"""Tick-based event scheduler for simulating road incidents."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Callable

from field_robot.environment_monitor import EnvironmentMonitor


@dataclass(frozen=True)
class ScheduledEvent:
    """Represents a scheduled environment change at a specific tick."""

    tick: int
    description: str
    action: Callable[[EnvironmentMonitor], None]


class EventScheduler:
    """Executes scheduled environment events at matching simulation ticks."""

    def __init__(self) -> None:
        self._events: list[ScheduledEvent] = []

    def schedule(self, tick: int, description: str, action: Callable[[EnvironmentMonitor], None]) -> None:
        self._events.append(ScheduledEvent(tick=tick, description=description, action=action))

    def run_tick(self, tick: int, env_monitor: EnvironmentMonitor) -> list[str]:
        """Trigger all events scheduled for the given tick."""
        triggered: list[str] = []
        for event in self._events:
            if event.tick == tick:
                event.action(env_monitor)
                triggered.append(event.description)
        return triggered
