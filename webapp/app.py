"""Pure map viewer Flask server — serves only the 3D map UI and `/api/map`."""

from __future__ import annotations

import json
import sys
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parent.parent
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from flask import Flask, jsonify, render_template, request  # noqa: E402
from flask_cors import CORS  # noqa: E402

from simulation.web_runtime import WebSimulationRuntime  # noqa: E402

WEBAPP_DIR = Path(__file__).resolve().parent
MAP_JSON_PATH = PROJECT_ROOT / "core" / "map_data.json"

app = Flask(
    __name__,
    template_folder=str(WEBAPP_DIR / "templates"),
    static_folder=str(WEBAPP_DIR / "static"),
)
CORS(app)
runtime = WebSimulationRuntime(MAP_JSON_PATH)


@app.route("/")
def index() -> str:
    """Serve the pure 3D city map viewer."""
    return render_template("index.html")


@app.route("/api/map", methods=["GET"])
def api_get_map():
    """Return `core/map_data.json` directly."""
    data = json.loads(MAP_JSON_PATH.read_text(encoding="utf-8"))
    return jsonify(data)


@app.route("/api/robots/state", methods=["GET"])
def api_robots_state():
    """Return current Field Robot states, coordinates, routes, and incidents."""
    return jsonify(runtime.get_state())


@app.route("/api/robots/start", methods=["POST"])
def api_robots_start():
    """Assign a battery rescue mission (with optional partner return flow)."""
    body = request.get_json(silent=True) or {}
    robot_id = str(body.get("robot_id", "ROBOT_1"))
    partner_flow = bool(body.get("partner_flow", True))
    return jsonify(runtime.start_mission(robot_id=robot_id, partner_flow=partner_flow))


@app.route("/api/robots/tick", methods=["POST"])
def api_robots_tick():
    """Advance all Field Robots by one simulation tick."""
    return jsonify(runtime.step())


@app.route("/api/robots/reset", methods=["POST"])
def api_robots_reset():
    """Reset Field Robot simulation back to initial map state."""
    return jsonify(runtime.reset())


@app.route("/api/robots/block-edge", methods=["POST"])
def api_robots_block_edge():
    """Dynamically block an edge on the city graph to test IncidentReport + detour."""
    body = request.get_json(silent=True) or {}
    u = str(body.get("u", ""))
    v = str(body.get("v", ""))
    if not u or not v:
        return jsonify({"error": "Missing u or v"}), 400
    return jsonify(runtime.block_edge(u, v, str(body.get("reason", "Dynamic block"))))


if __name__ == "__main__":
    app.run(host="127.0.0.1", port=5000, debug=True)
