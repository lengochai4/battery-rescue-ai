"""Interactive 2D HTML/SVG map visualizer for Field Robot simulation."""

from __future__ import annotations

import json
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Any

from field_robot.environment_monitor import EnvironmentMonitor
from field_robot.robot_manager import RobotManager
from shared.enums import EdgeState

# Fixed 2D layout coordinates (x, y) on a 900x540 canvas for CITY_GRAPH nodes
DEFAULT_NODE_POSITIONS: dict[str, tuple[int, int]] = {
    "N01": (90, 120),
    "N02": (240, 100),
    "N03": (410, 90),
    "N04": (150, 260),
    "N05": (310, 220),
    "N06": (490, 180),
    "S01": (390, 320),
    "N08": (230, 390),
    "N09": (400, 440),
    "N10": (540, 360),
    "N12": (560, 250),
    "N15": (690, 330),
    "N20": (820, 330),
}


@dataclass
class TickSnapshot:
    """State snapshot for a single simulation tick."""

    tick: int
    events: list[str]
    robots: dict[str, dict[str, Any]]
    blocked_edges: list[list[str]]
    incidents_count: int
    deliveries_count: int
    failures_count: int


class SimulationRecorder:
    """Records tick-by-tick simulation state and renders an interactive HTML map."""

    def __init__(
        self,
        graph: dict[str, dict[str, float]],
        node_positions: dict[str, tuple[int, int]] | None = None,
    ) -> None:
        self._graph = graph
        self._node_positions = dict(node_positions or DEFAULT_NODE_POSITIONS)
        self.snapshots: list[TickSnapshot] = []

    def record_tick(
        self,
        tick: int,
        manager: RobotManager,
        env_monitor: EnvironmentMonitor,
        events: list[str] | None = None,
        incidents_count: int = 0,
        deliveries_count: int = 0,
        failures_count: int = 0,
    ) -> TickSnapshot:
        """Capture robot states, routes, and blocked edges for the current tick."""
        robots_data: dict[str, dict[str, Any]] = {}
        for rid in manager.list_robot_ids():
            agent = manager.get(rid)
            r = agent.robot
            robots_data[rid] = {
                "position": r.position,
                "energy_level": round(r.energy_level, 2),
                "status": r.status.value,
                "mission_id": r.current_mission_id,
                "route": list(r.current_route),
                "route_version": r.route_version,
                "carried_battery_id": r.carried_battery_id,
            }

        blocked: list[list[str]] = []
        seen_edges: set[tuple[str, str]] = set()
        for u, neighbors in self._graph.items():
            for v in neighbors:
                pair = tuple(sorted((u, v)))
                if pair in seen_edges:
                    continue
                seen_edges.add(pair)
                if env_monitor.check_edge(u, v).state == EdgeState.BLOCKED:
                    blocked.append([u, v])

        snap = TickSnapshot(
            tick=tick,
            events=list(events or []),
            robots=robots_data,
            blocked_edges=blocked,
            incidents_count=incidents_count,
            deliveries_count=deliveries_count,
            failures_count=failures_count,
        )
        self.snapshots.append(snap)
        return snap

    def export_html(
        self,
        output_path: str | Path,
        station_nodes: list[str] | None = None,
        customer_nodes: list[str] | None = None,
    ) -> Path:
        """Write a self-contained interactive HTML map viewer to output_path."""
        out = Path(output_path)
        out.parent.mkdir(parents=True, exist_ok=True)

        edges: list[dict[str, Any]] = []
        seen: set[tuple[str, str]] = set()
        for u, neighbors in self._graph.items():
            for v, weight in neighbors.items():
                pair = tuple(sorted((u, v)))
                if pair in seen:
                    continue
                seen.add(pair)
                edges.append({"u": u, "v": v, "weight": weight})

        payload = {
            "nodes": {
                n: {"x": pos[0], "y": pos[1]}
                for n, pos in self._node_positions.items()
                if n in self._graph
            },
            "edges": edges,
            "stations": station_nodes or ["S01"],
            "customers": customer_nodes or ["N20"],
            "snapshots": [asdict(s) for s in self.snapshots],
        }

        html = _HTML_TEMPLATE.replace("__SIMULATION_DATA__", json.dumps(payload))
        out.write_text(html, encoding="utf-8")
        return out


_HTML_TEMPLATE = """<!DOCTYPE html>
<html lang="vi">
<head>
  <meta charset="UTF-8" />
  <meta name="viewport" content="width=device-width, initial-scale=1.0" />
  <title>Battery Rescue AI — Field Robot 2D Map</title>
  <style>
    :root {
      --bg: #0f172a;
      --panel: #1e293b;
      --border: #334155;
      --text: #f8fafc;
      --muted: #94a3b8;
      --accent: #38bdf8;
      --green: #22c55e;
      --red: #ef4444;
      --amber: #f59e0b;
    }
    * { box-sizing: border-box; font-family: system-ui, -apple-system, sans-serif; }
    body { margin: 0; background: var(--bg); color: var(--text); display: flex; flex-direction: column; min-height: 100vh; }
    header { padding: 14px 24px; border-bottom: 1px solid var(--border); display: flex; justify-content: space-between; align-items: center; background: #0b1220; }
    header h1 { margin: 0; font-size: 18px; }
    .controls { display: flex; gap: 10px; align-items: center; flex-wrap: wrap; }
    button { background: var(--accent); color: #0f172a; border: none; padding: 7px 14px; border-radius: 6px; font-weight: 600; cursor: pointer; }
    button.secondary { background: var(--panel); color: var(--text); border: 1px solid var(--border); }
    .layout { display: grid; grid-template-columns: 1fr 340px; gap: 16px; padding: 16px 24px; flex: 1; }
    .card { background: var(--panel); border: 1px solid var(--border); border-radius: 10px; padding: 14px; }
    svg { width: 100%; height: auto; background: #0b1220; border-radius: 8px; border: 1px solid var(--border); }
    .robot-card { background: #0f172a; border: 1px solid var(--border); border-radius: 8px; padding: 10px; margin-bottom: 10px; }
    .badge { display: inline-block; padding: 2px 8px; border-radius: 999px; font-size: 11px; font-weight: 600; background: #1d4ed8; }
    .badge.done { background: #15803d; }
    .badge.fail { background: #b91c1c; }
    .badge.warn { background: #b45309; }
    .events { max-height: 220px; overflow-y: auto; font-size: 13px; color: var(--muted); }
    .legend { display: flex; gap: 16px; font-size: 12px; color: var(--muted); margin-top: 10px; flex-wrap: wrap; }
    @media (max-width: 960px) { .layout { grid-template-columns: 1fr; } }
  </style>
</head>
<body>
  <header>
    <h1>Battery Rescue AI — Field Robot 2D Map Simulation</h1>
    <div class="controls">
      <button id="playBtn">Play</button>
      <button id="prevBtn" class="secondary">Prev</button>
      <button id="nextBtn" class="secondary">Next</button>
      <input id="tickSlider" type="range" min="0" max="0" value="0" />
      <span id="tickLabel">Tick 0</span>
    </div>
  </header>

  <div class="layout">
    <div class="card">
      <svg id="mapSvg" viewBox="0 0 900 520"></svg>
      <div class="legend">
        <span>&#9679; Giao lộ</span>
        <span style="color:#f59e0b">&#9632; Swap Station (S01)</span>
        <span style="color:#22c55e">&#9733; Customer (N20)</span>
        <span style="color:#ef4444">&#9473; Đường bị chặn</span>
        <span style="color:#38bdf8">&#9473; Route hiện tại</span>
      </div>
    </div>

    <div class="card">
      <h3 style="margin-top:0">Trạng thái Robot</h3>
      <div id="robotList"></div>
      <h3>Sự kiện &amp; Thống kê</h3>
      <div id="stats" style="font-size:13px; margin-bottom:8px;"></div>
      <div id="eventLog" class="events"></div>
    </div>
  </div>

  <script>
    const DATA = __SIMULATION_DATA__;
    const svg = document.getElementById("mapSvg");
    const slider = document.getElementById("tickSlider");
    const tickLabel = document.getElementById("tickLabel");
    const robotList = document.getElementById("robotList");
    const eventLog = document.getElementById("eventLog");
    const stats = document.getElementById("stats");
    const playBtn = document.getElementById("playBtn");

    let currentIdx = 0;
    let timer = null;
    slider.max = Math.max(0, DATA.snapshots.length - 1);

    function el(tag, attrs = {}) {
      const node = document.createElementNS("http://www.w3.org/2000/svg", tag);
      for (const [k, v] of Object.entries(attrs)) node.setAttribute(k, v);
      return node;
    }

    function render(idx) {
      currentIdx = Math.max(0, Math.min(idx, DATA.snapshots.length - 1));
      slider.value = currentIdx;
      const snap = DATA.snapshots[currentIdx];
      if (!snap) return;

      tickLabel.textContent = `Tick ${snap.tick}`;
      svg.innerHTML = "";

      const blockedSet = new Set(snap.blocked_edges.map(e => e.slice().sort().join("-")));

      // Draw edges
      for (const edge of DATA.edges) {
        const p1 = DATA.nodes[edge.u], p2 = DATA.nodes[edge.v];
        if (!p1 || !p2) continue;
        const key = [edge.u, edge.v].sort().join("-");
        const isBlocked = blockedSet.has(key);
        svg.appendChild(el("line", {
          x1: p1.x, y1: p1.y, x2: p2.x, y2: p2.y,
          stroke: isBlocked ? "#ef4444" : "#334155",
          "stroke-width": isBlocked ? 4 : 2,
          "stroke-dasharray": isBlocked ? "8 5" : ""
        }));
        const mx = (p1.x + p2.x) / 2, my = (p1.y + p2.y) / 2;
        const lbl = el("text", { x: mx, y: my - 6, fill: "#64748b", "font-size": 11, "text-anchor": "middle" });
        lbl.textContent = edge.weight;
        svg.appendChild(lbl);
      }

      // Draw active routes
      const colors = { R01: "#38bdf8", R02: "#a855f7" };
      for (const [rid, r] of Object.entries(snap.robots)) {
        if (!r.route || r.route.length < 2) continue;
        const pts = r.route.map(n => DATA.nodes[n]).filter(Boolean).map(p => `${p.x},${p.y}`).join(" ");
        svg.appendChild(el("polyline", {
          points: pts, fill: "none", stroke: colors[rid] || "#38bdf8",
          "stroke-width": 3, "stroke-opacity": 0.65
        }));
      }

      // Draw nodes
      for (const [name, pos] of Object.entries(DATA.nodes)) {
        const isStation = DATA.stations.includes(name);
        const isCustomer = DATA.customers.includes(name);
        const fill = isStation ? "#f59e0b" : (isCustomer ? "#22c55e" : "#475569");
        svg.appendChild(el("circle", { cx: pos.x, cy: pos.y, r: isStation || isCustomer ? 15 : 11, fill, stroke: "#f8fafc", "stroke-width": 1.5 }));
        const t = el("text", { x: pos.x, y: pos.y + 4, fill: "#0f172a", "font-size": 11, "font-weight": "bold", "text-anchor": "middle" });
        t.textContent = name;
        svg.appendChild(t);
      }

      // Draw robots
      let offset = 0;
      robotList.innerHTML = "";
      for (const [rid, r] of Object.entries(snap.robots)) {
        const pos = DATA.nodes[r.position];
        if (pos) {
          const rx = pos.x + offset, ry = pos.y - 24;
          svg.appendChild(el("rect", { x: rx - 18, y: ry - 12, width: 36, height: 22, rx: 6, fill: colors[rid] || "#38bdf8", stroke: "#fff", "stroke-width": 1.5 }));
          const rt = el("text", { x: rx, y: ry + 3, fill: "#0f172a", "font-size": 11, "font-weight": "bold", "text-anchor": "middle" });
          rt.textContent = rid;
          svg.appendChild(rt);
          offset += 20;
        }
        const cls = r.status === "COMPLETED" ? "done" : (r.status === "FAILED" ? "fail" : (r.status === "BLOCKED" || r.status === "WAITING_FOR_ROUTE" ? "warn" : ""));
        robotList.innerHTML += `
          <div class="robot-card">
            <div style="display:flex;justify-content:space-between;align-items:center;">
              <strong>${rid}</strong>
              <span class="badge ${cls}">${r.status}</span>
            </div>
            <div style="font-size:12px;color:#cbd5e1;margin-top:6px;">
              Vị trí: <b>${r.position}</b> | Pin xe: <b>${r.energy_level}</b><br/>
              Route v${r.route_version} | Pin giao: <b>${r.carried_battery_id || "—"}</b>
            </div>
          </div>`;
      }

      stats.innerHTML = `Incidents: <b>${snap.incidents_count}</b> | Deliveries: <b>${snap.deliveries_count}</b> | Failures: <b>${snap.failures_count}</b>`;
      eventLog.innerHTML = snap.events.length
        ? snap.events.map(e => `<div>• ${e}</div>`).join("")
        : "<div>Không có sự kiện mới ở tick này.</div>";
    }

    slider.addEventListener("input", e => render(Number(e.target.value)));
    document.getElementById("prevBtn").addEventListener("click", () => render(currentIdx - 1));
    document.getElementById("nextBtn").addEventListener("click", () => render(currentIdx + 1));
    playBtn.addEventListener("click", () => {
      if (timer) {
        clearInterval(timer);
        timer = null;
        playBtn.textContent = "Play";
      } else {
        playBtn.textContent = "Pause";
        timer = setInterval(() => {
          if (currentIdx >= DATA.snapshots.length - 1) {
            clearInterval(timer);
            timer = null;
            playBtn.textContent = "Play";
          } else {
            render(currentIdx + 1);
          }
        }, 750);
      }
    });

    render(0);
  </script>
</body>
</html>
"""
