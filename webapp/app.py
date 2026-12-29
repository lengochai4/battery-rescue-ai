"""Pure map viewer Flask server — serves only the 3D map UI and `/api/map`."""

from __future__ import annotations

import json
import sys
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parent.parent
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from flask import Flask, jsonify, render_template  # noqa: E402
from flask_cors import CORS  # noqa: E402

WEBAPP_DIR = Path(__file__).resolve().parent
MAP_JSON_PATH = PROJECT_ROOT / "core" / "map_data.json"

app = Flask(
    __name__,
    template_folder=str(WEBAPP_DIR / "templates"),
    static_folder=str(WEBAPP_DIR / "static"),
)
CORS(app)


@app.route("/")
def index() -> str:
    """Serve the pure 3D city map viewer."""
    return render_template("index.html")


@app.route("/api/map", methods=["GET"])
def api_get_map():
    """Return `core/map_data.json` directly."""
    data = json.loads(MAP_JSON_PATH.read_text(encoding="utf-8"))
    return jsonify(data)


if __name__ == "__main__":
    app.run(host="127.0.0.1", port=5000, debug=True)
