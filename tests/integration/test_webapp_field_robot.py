"""Integration tests for Flask webapp Field Robot API endpoints."""

from webapp.app import app


def test_webapp_field_robot_mission_lifecycle() -> None:
    client = app.test_client()

    reset_resp = client.post("/api/robots/reset")
    assert reset_resp.status_code == 200
    assert len(reset_resp.get_json()["robots"]) == 5

    start_resp = client.post(
        "/api/robots/start",
        json={"robot_id": "ROBOT_1", "partner_flow": True},
    )
    assert start_resp.status_code == 200
    assert start_resp.get_json()["assignment"]["accepted"] is True

    final_status = None
    for _ in range(30):
        tick_resp = client.post("/api/robots/tick")
        assert tick_resp.status_code == 200
        robots = tick_resp.get_json()["robots"]
        r1 = next(r for r in robots if r["robot_id"] == "ROBOT_1")
        if r1["status"] == "COMPLETED":
            final_status = r1["status"]
            break

    assert final_status == "COMPLETED"
