/**
 * 3D map & Field Robot Agent live controller.
 */
import { ApiClient } from "./api.js";
import { CityScene3D } from "./scene3d.js";

const viewportEl = document.getElementById("viewport-3d");
const coordReadout = document.getElementById("coord-readout");
const btnResetView = document.getElementById("btn-reset-view");
const btnStartMission = document.getElementById("btn-start-mission");
const btnPlayPause = document.getElementById("btn-play-pause");
const btnStepTick = document.getElementById("btn-step-tick");
const btnResetRobots = document.getElementById("btn-reset-robots");
const simTickBadge = document.getElementById("sim-tick-badge");
const robotCardsEl = document.getElementById("robot-cards");

let playTimer = null;

const scene = new CityScene3D(viewportEl, {
  onHoverCoord: (wx, wy) => {
    coordReadout.textContent = `XY: (${wx.toFixed(1)}, ${wy.toFixed(1)}) m`;
  },
});

function renderState(state) {
  if (!state) return;
  simTickBadge.textContent = `Tick ${state.tick}`;
  scene.updateRobots(state.robots || []);

  robotCardsEl.innerHTML = (state.robots || [])
    .map(
      (r) => `
      <div class="robot-mini-card">
        <div class="robot-mini-top">
          <strong>${r.robot_id}</strong>
          <span class="status-pill">${r.status}</span>
        </div>
        <div class="robot-mini-meta">
          Node: <b>${r.position}</b> · Pin xe: <b>${r.energy_level}</b><br/>
          Route v${r.route_version} · Pin giao: <b>${r.carried_battery_id || "—"}</b>
        </div>
      </div>`
    )
    .join("");
}

function stopAutoPlay() {
  if (playTimer) {
    clearInterval(playTimer);
    playTimer = null;
  }
  btnPlayPause.textContent = "Play";
}

btnResetView.addEventListener("click", () => scene.resetOverview());

btnStartMission.addEventListener("click", async () => {
  const res = await ApiClient.startMission("ROBOT_1", true);
  renderState(res.state);
});

btnStepTick.addEventListener("click", async () => {
  const state = await ApiClient.stepTick();
  renderState(state);
});

btnPlayPause.addEventListener("click", () => {
  if (playTimer) {
    stopAutoPlay();
    return;
  }
  btnPlayPause.textContent = "Pause";
  playTimer = setInterval(async () => {
    const state = await ApiClient.stepTick();
    renderState(state);
    const r1 = (state.robots || []).find((r) => r.robot_id === "ROBOT_1");
    if (r1 && (r1.status === "COMPLETED" || r1.status === "FAILED")) {
      stopAutoPlay();
    }
  }, 650);
});

btnResetRobots.addEventListener("click", async () => {
  stopAutoPlay();
  const state = await ApiClient.resetRobots();
  renderState(state);
});

async function init() {
  const mapData = await ApiClient.fetchMap();
  scene.loadMap(mapData);
  const state = await ApiClient.fetchRobotState();
  renderState(state);
}

init();
