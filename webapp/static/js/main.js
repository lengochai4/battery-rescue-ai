/**
 * Pure 3D map bootstrap — loads `/api/map` and renders the Three.js city map.
 */
import { ApiClient } from "./api.js";
import { CityScene3D } from "./scene3d.js";

const viewportEl = document.getElementById("viewport-3d");
const coordReadout = document.getElementById("coord-readout");
const btnResetView = document.getElementById("btn-reset-view");

const scene = new CityScene3D(viewportEl, {
  onHoverCoord: (wx, wy) => {
    coordReadout.textContent = `XY: (${wx.toFixed(1)}, ${wy.toFixed(1)}) m`;
  },
});

btnResetView.addEventListener("click", () => {
  scene.resetOverview();
});

async function init() {
  const mapData = await ApiClient.fetchMap();
  scene.loadMap(mapData);
}

init();
