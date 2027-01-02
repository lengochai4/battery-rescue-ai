"""Communication adapters for Dispatcher and Swap Station ports."""

from __future__ import annotations

import logging
import time
from typing import Any, Callable, Optional

logger = logging.getLogger(__name__)


class InProcessDispatcherAdapter:
    """In-process implementation of DispatcherPort."""

    def __init__(
        self,
        on_incident: Optional[Callable[[dict[str, Any]], None]] = None,
        on_status: Optional[Callable[[dict[str, Any]], None]] = None,
        on_delivery: Optional[Callable[[dict[str, Any]], None]] = None,
        on_failure: Optional[Callable[[dict[str, Any]], None]] = None,
    ) -> None:
        self._on_incident = on_incident
        self._on_status = on_status
        self._on_delivery = on_delivery
        self._on_failure = on_failure
        self.incidents: list[dict[str, Any]] = []
        self.statuses: list[dict[str, Any]] = []
        self.deliveries: list[dict[str, Any]] = []
        self.failures: list[dict[str, Any]] = []

    def send_incident_report(self, report: dict[str, Any]) -> None:
        self.incidents.append(report)
        if self._on_incident:
            self._on_incident(report)

    def send_robot_status(self, status: dict[str, Any]) -> None:
        self.statuses.append(status)
        if self._on_status:
            self._on_status(status)

    def send_delivery_confirmation(self, confirmation: dict[str, Any]) -> None:
        self.deliveries.append(confirmation)
        if self._on_delivery:
            self._on_delivery(confirmation)

    def send_robot_failure(self, failure: dict[str, Any]) -> None:
        self.failures.append(failure)
        if self._on_failure:
            self._on_failure(failure)


class InProcessSwapAdapter:
    """In-process implementation of SwapStationPort with bounded retries."""

    def __init__(
        self,
        handler: Callable[[dict[str, Any]], dict[str, Any]],
        return_handler: Optional[Callable[[dict[str, Any]], dict[str, Any]]] = None,
        retry_count: int = 3,
        retry_delay_seconds: float = 0.0,
    ) -> None:
        self._handler = handler
        self._return_handler = return_handler
        self._retry_count = max(1, retry_count)
        self._retry_delay_seconds = max(0.0, retry_delay_seconds)
        self.requests: list[dict[str, Any]] = []
        self.return_requests: list[dict[str, Any]] = []

    def request_pickup(self, request: dict[str, Any]) -> dict[str, Any]:
        """Send PickupRequest (without logging credential_ref) with bounded retries."""
        self.requests.append(
            {k: v for k, v in request.items() if k != "credential_ref"}
        )
        last_error: Optional[Exception] = None
        for attempt in range(1, self._retry_count + 1):
            try:
                return self._handler(request)
            except Exception as exc:
                last_error = exc
                logger.warning(
                    "Pickup request attempt %d/%d failed for mission=%s: %s",
                    attempt,
                    self._retry_count,
                    request.get("mission_id"),
                    exc,
                )
                if attempt < self._retry_count and self._retry_delay_seconds > 0:
                    time.sleep(self._retry_delay_seconds)
        raise RuntimeError(f"Pickup request failed after {self._retry_count} attempts: {last_error}")

    def return_battery(self, request: dict[str, Any]) -> dict[str, Any]:
        """Send BatteryReturnRequest to Swap Station (partner return flow R1->R4)."""
        self.return_requests.append(dict(request))
        if self._return_handler is None:
            return {
                "mission_id": request.get("mission_id", ""),
                "reservation_id": request.get("reservation_id"),
                "station_id": request.get("station_id", ""),
                "robot_id": request.get("robot_id", ""),
                "compartment_id": request.get("compartment_id"),
                "success": True,
                "reason": None,
            }
        return self._return_handler(request)
