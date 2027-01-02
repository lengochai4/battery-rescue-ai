/**
 * Pure 3D Three.js City Map Renderer (Daylight + Overview with free Orbit/Zoom).
 *
 * Coordinate mapping (100% aligned with Webots city_zone.wbt):
 *   Webots (x, y)  --->  Three.js (x, height, -y)
 *   +X = East (right), +Y_webots = North (-Z in Three.js), +Y_three = Up
 */

import * as THREE from "three";
import { OrbitControls } from "three/addons/controls/OrbitControls.js";
import { EffectComposer } from "three/addons/postprocessing/EffectComposer.js";
import { RenderPass } from "three/addons/postprocessing/RenderPass.js";
import { UnrealBloomPass } from "three/addons/postprocessing/UnrealBloomPass.js";
import { OutputPass } from "three/addons/postprocessing/OutputPass.js";

const ROBOT_HEX = {
  ROBOT_1: 0x06d6ff, // Cyan (Downtown HQ)
  ROBOT_2: 0x2589ff, // Electric Blue (NE)
  ROBOT_3: 0x10e893, // Emerald Green (NW)
  ROBOT_4: 0xffae19, // Amber Gold (SE)
  ROBOT_5: 0xe84aff, // Neon Magenta (SW)
};

const DAYLIGHT = {
  skyTop: 0x2f7ed8,
  skyHorizon: 0xbce0ff,
  fogColor: 0xaad4f5,
  fogDensity: 0.0011,
  sunColor: 0xfff8e7,
  sunIntensity: 2.25,
  sunPos: [110, 165, 95],
  hemiSky: 0xd8eeff,
  hemiGround: 0x3d5440,
  hemiIntensity: 1.05,
  groundColor: 0x2e5934,
  skirtColor: 0x264b2c,
  roadColor: 0x364152,
  bloomStrength: 0.18,
  bloomThreshold: 0.86,
  bloomRadius: 0.35,
  windowEmissive: 0.14,
  waterDeep: 0x0b528c,
  waterShallow: 0x1d88c9,
  waterFoam: 0x9ce3ff,
};

const OVERVIEW_CAM_POS = new THREE.Vector3(-138, 114, 148);
const OVERVIEW_TARGET = new THREE.Vector3(6, 0, -4);

function w2t(wx, wy, height = 0) {
  return new THREE.Vector3(wx, height, -wy);
}

function hashSeed(str) {
  let h = 2166136261;
  for (let i = 0; i < str.length; i++) {
    h ^= str.charCodeAt(i);
    h = Math.imul(h, 16777619);
  }
  return (h >>> 0) / 4294967295;
}

function createSkyDome() {
  const geo = new THREE.SphereGeometry(480, 32, 20);
  const mat = new THREE.ShaderMaterial({
    side: THREE.BackSide,
    depthWrite: false,
    uniforms: {
      uTopColor: { value: new THREE.Color(DAYLIGHT.skyTop) },
      uHorizonColor: { value: new THREE.Color(DAYLIGHT.skyHorizon) },
    },
    vertexShader: `
      varying vec3 vPos;
      void main() {
        vPos = position;
        gl_Position = projectionMatrix * modelViewMatrix * vec4(position, 1.0);
      }
    `,
    fragmentShader: `
      uniform vec3 uTopColor;
      uniform vec3 uHorizonColor;
      varying vec3 vPos;
      void main() {
        float h = clamp(normalize(vPos).y * 1.4, 0.0, 1.0);
        vec3 col = mix(uHorizonColor, uTopColor, pow(h, 0.65));
        gl_FragColor = vec4(col, 1.0);
      }
    `,
  });
  return new THREE.Mesh(geo, mat);
}

function createWindowTextures(accentList, baseHex, seedOffset = 0) {
  const w = 256;
  const h = 512;
  const diffCanvas = document.createElement("canvas");
  diffCanvas.width = w;
  diffCanvas.height = h;
  const dctx = diffCanvas.getContext("2d");

  const emisCanvas = document.createElement("canvas");
  emisCanvas.width = w;
  emisCanvas.height = h;
  const ectx = emisCanvas.getContext("2d");

  dctx.fillStyle = baseHex;
  dctx.fillRect(0, 0, w, h);
  ectx.fillStyle = "#000000";
  ectx.fillRect(0, 0, w, h);

  const cols = 8;
  const rows = 20;
  const padX = 6;
  const padY = 6;
  const cellW = w / cols;
  const cellH = h / rows;

  for (let r = 1; r < rows - 1; r++) {
    dctx.fillStyle = "rgba(255,255,255,0.06)";
    dctx.fillRect(0, r * cellH - 1, w, 2);
    for (let c = 0; c < cols; c++) {
      const rnd = hashSeed(`${seedOffset}_${r}_${c}`);
      const x = c * cellW + padX * 0.6;
      const y = r * cellH + padY * 0.6;
      const ww = cellW - padX * 1.2;
      const wh = cellH - padY * 1.2;

      if (rnd > 0.36) {
        const litColor = accentList[Math.floor(rnd * 97) % accentList.length];
        dctx.fillStyle = litColor;
        dctx.fillRect(x, y, ww, wh);
        ectx.fillStyle = litColor;
        ectx.fillRect(x, y, ww, wh);
      } else {
        dctx.fillStyle = "#182436";
        dctx.fillRect(x, y, ww, wh);
      }
    }
  }

  const map = new THREE.CanvasTexture(diffCanvas);
  map.wrapS = THREE.RepeatWrapping;
  map.wrapT = THREE.RepeatWrapping;
  map.colorSpace = THREE.SRGBColorSpace;

  const emissiveMap = new THREE.CanvasTexture(emisCanvas);
  emissiveMap.wrapS = THREE.RepeatWrapping;
  emissiveMap.wrapT = THREE.RepeatWrapping;
  emissiveMap.colorSpace = THREE.SRGBColorSpace;

  return { map, emissiveMap };
}

function createLabelSprite(
  text,
  bgColor = "rgba(15, 23, 42, 0.86)",
  borderColor = "#38bdf8",
  textColor = "#f8fafc"
) {
  const canvas = document.createElement("canvas");
  canvas.width = 256;
  canvas.height = 80;
  const ctx = canvas.getContext("2d");

  ctx.clearRect(0, 0, canvas.width, canvas.height);
  ctx.beginPath();
  ctx.roundRect(10, 10, canvas.width - 20, canvas.height - 20, 16);
  ctx.fillStyle = bgColor;
  ctx.fill();
  ctx.lineWidth = 4;
  ctx.strokeStyle = borderColor;
  ctx.stroke();

  ctx.font = "bold 34px system-ui, -apple-system, Segoe UI, sans-serif";
  ctx.fillStyle = textColor;
  ctx.textAlign = "center";
  ctx.textBaseline = "middle";
  ctx.fillText(text, canvas.width / 2, canvas.height / 2 + 1);

  const tex = new THREE.CanvasTexture(canvas);
  tex.colorSpace = THREE.SRGBColorSpace;
  const mat = new THREE.SpriteMaterial({ map: tex, transparent: true, depthTest: false });
  const sprite = new THREE.Sprite(mat);
  sprite.scale.set(9.5, 3.0, 1);
  sprite.renderOrder = 20;
  return sprite;
}

export class CityScene3D {
  constructor(container, { onHoverCoord } = {}) {
    this.container = container;
    this.onHoverCoord = onHoverCoord || (() => {});

    this.mapData = null;
    this.nodeById = {};

    // Ambient scenery animations only (water, fountains, floating battery capsules, beacons)
    this.waterUniforms = null;
    this.rotoHoloRing = null;
    this.depotCapsules = [];
    this.fountainJets = [];
    this.barrierBeacons = [];
    this.aviationBeacons = [];
    this.robotMeshes = {};
    this.robotTargets = {};
    this.routeLines = {};

    this._initRendererAndScene();
    this._initHoverTracker();
    this._startLoop();
  }

  _initRendererAndScene() {
    const w = this.container.clientWidth || window.innerWidth;
    const h = this.container.clientHeight || window.innerHeight;

    this.scene = new THREE.Scene();
    this.scene.fog = new THREE.FogExp2(DAYLIGHT.fogColor, DAYLIGHT.fogDensity);

    this.camera = new THREE.PerspectiveCamera(48, w / h, 1, 950);
    this.camera.position.copy(OVERVIEW_CAM_POS);

    this.renderer = new THREE.WebGLRenderer({
      antialias: true,
      powerPreference: "high-performance",
    });
    this.renderer.setSize(w, h);
    this.renderer.setPixelRatio(Math.min(window.devicePixelRatio, 2));
    this.renderer.shadowMap.enabled = true;
    this.renderer.shadowMap.type = THREE.PCFSoftShadowMap;
    this.renderer.toneMapping = THREE.ACESFilmicToneMapping;
    this.renderer.toneMappingExposure = 1.05;
    this.container.appendChild(this.renderer.domElement);

    this.composer = new EffectComposer(this.renderer);
    this.composer.addPass(new RenderPass(this.scene, this.camera));
    this.bloomPass = new UnrealBloomPass(
      new THREE.Vector2(w, h),
      DAYLIGHT.bloomStrength,
      DAYLIGHT.bloomRadius,
      DAYLIGHT.bloomThreshold
    );
    this.composer.addPass(this.bloomPass);
    this.composer.addPass(new OutputPass());

    // Free OrbitControls (rotate, pan, zoom)
    this.controls = new OrbitControls(this.camera, this.renderer.domElement);
    this.controls.enableDamping = true;
    this.controls.dampingFactor = 0.06;
    this.controls.maxPolarAngle = Math.PI * 0.475;
    this.controls.minDistance = 24;
    this.controls.maxDistance = 360;
    this.controls.target.copy(OVERVIEW_TARGET);

    // Daylight sky & lighting
    this.scene.add(createSkyDome());

    const hemiLight = new THREE.HemisphereLight(
      DAYLIGHT.hemiSky,
      DAYLIGHT.hemiGround,
      DAYLIGHT.hemiIntensity
    );
    this.scene.add(hemiLight);

    const sunLight = new THREE.DirectionalLight(DAYLIGHT.sunColor, DAYLIGHT.sunIntensity);
    sunLight.position.set(...DAYLIGHT.sunPos);
    sunLight.castShadow = true;
    sunLight.shadow.mapSize.set(2048, 2048);
    sunLight.shadow.camera.near = 20;
    sunLight.shadow.camera.far = 420;
    const d = 140;
    sunLight.shadow.camera.left = -d;
    sunLight.shadow.camera.right = d;
    sunLight.shadow.camera.top = d;
    sunLight.shadow.camera.bottom = -d;
    sunLight.shadow.bias = -0.0005;
    this.scene.add(sunLight);

    window.addEventListener("resize", () => this._onResize());
  }

  _onResize() {
    const w = this.container.clientWidth || window.innerWidth;
    const h = this.container.clientHeight || window.innerHeight;
    this.camera.aspect = w / h;
    this.camera.updateProjectionMatrix();
    this.renderer.setSize(w, h);
    this.composer.setSize(w, h);
    this.bloomPass.setSize(w, h);
  }

  _initHoverTracker() {
    const raycaster = new THREE.Raycaster();
    const pointer = new THREE.Vector2();
    const groundPlane = new THREE.Plane(new THREE.Vector3(0, 1, 0), -0.35);
    const hit = new THREE.Vector3();

    this.renderer.domElement.addEventListener("pointermove", (e) => {
      if (!this.mapData) return;
      const rect = this.renderer.domElement.getBoundingClientRect();
      pointer.x = ((e.clientX - rect.left) / rect.width) * 2 - 1;
      pointer.y = -((e.clientY - rect.top) / rect.height) * 2 + 1;
      raycaster.setFromCamera(pointer, this.camera);
      if (!raycaster.ray.intersectPlane(groundPlane, hit)) return;

      const wx = hit.x;
      const wy = -hit.z;
      const b = this.mapData.world.bounds;
      if (wx >= b.min_x && wx <= b.max_x && wy >= b.min_y && wy <= b.max_y) {
        this.onHoverCoord(wx, wy);
      }
    });
  }

  resetOverview() {
    this._camTransition = {
      startPos: this.camera.position.clone(),
      endPos: OVERVIEW_CAM_POS.clone(),
      startTarget: this.controls.target.clone(),
      endTarget: OVERVIEW_TARGET.clone(),
      t: 0,
    };
  }

  // =========================================================================
  // Build Pure 3D City Map from `core/map_data.json`
  // =========================================================================
  loadMap(mapData) {
    this.mapData = mapData;
    this.nodeById = Object.fromEntries(mapData.graph.nodes.map((n) => [n.id, n]));

    this._buildTerrainAndRiver();
    this._buildBridges();
    this._buildRoadsAndNodes();
    this._buildRotoHQ();
    this._buildParks();
    this._buildBuildings();
    this._buildTrees();
    this._buildVehicles();
    this._buildStationsAndRobots();
    this._buildBatteryDepots();
    this._buildBarriers();
  }

  _buildTerrainAndRiver() {
    const w = this.mapData.world.width;
    const h = this.mapData.world.height;
    const rv = this.mapData.river;

    const skirtMat = new THREE.MeshStandardMaterial({
      color: DAYLIGHT.skirtColor,
      roughness: 0.95,
      metalness: 0.02,
    });
    const skirt = new THREE.Mesh(new THREE.PlaneGeometry(1200, 1200), skirtMat);
    skirt.rotation.x = -Math.PI / 2;
    skirt.position.y = -0.5;
    this.scene.add(skirt);

    const groundMat = new THREE.MeshStandardMaterial({
      color: DAYLIGHT.groundColor,
      roughness: 0.92,
      metalness: 0.04,
    });

    const northH = h / 2 - rv.y_max;
    const northCy = rv.y_max + northH / 2;
    const northMesh = new THREE.Mesh(new THREE.BoxGeometry(w, 0.5, northH), groundMat);
    northMesh.position.set(0, 0.05, -northCy);
    northMesh.receiveShadow = true;
    this.scene.add(northMesh);

    const southH = rv.y_min - -h / 2;
    const southCy = -h / 2 + southH / 2;
    const southMesh = new THREE.Mesh(new THREE.BoxGeometry(w, 0.5, southH), groundMat);
    southMesh.position.set(0, 0.05, -southCy);
    southMesh.receiveShadow = true;
    this.scene.add(southMesh);

    const border = new THREE.LineSegments(
      new THREE.EdgesGeometry(new THREE.BoxGeometry(w, 1.4, h)),
      new THREE.LineBasicMaterial({ color: 0x334155, transparent: true, opacity: 0.65 })
    );
    border.position.set(0, 0.5, 0);
    this.scene.add(border);

    // River embankments
    const bankMat = new THREE.MeshStandardMaterial({ color: 0x64748b, roughness: 0.78, metalness: 0.15 });
    const trimMat = new THREE.MeshStandardMaterial({
      color: 0x38bdf8,
      emissive: 0x0ea5e9,
      emissiveIntensity: 0.7,
    });
    for (const bankY of [rv.y_max, rv.y_min]) {
      const bank = new THREE.Mesh(new THREE.BoxGeometry(w, 0.72, 0.65), bankMat);
      bank.position.set(0, 0.16, -bankY);
      bank.receiveShadow = true;
      this.scene.add(bank);

      const trim = new THREE.Mesh(new THREE.BoxGeometry(w, 0.08, 0.14), trimMat);
      trim.position.set(0, 0.55, -bankY);
      this.scene.add(trim);
    }

    // Animated GLSL Water Shader
    this.waterUniforms = {
      uTime: { value: 0 },
      uDeep: { value: new THREE.Color(DAYLIGHT.waterDeep) },
      uShallow: { value: new THREE.Color(DAYLIGHT.waterShallow) },
      uFoam: { value: new THREE.Color(DAYLIGHT.waterFoam) },
    };
    const waterMat = new THREE.ShaderMaterial({
      uniforms: this.waterUniforms,
      vertexShader: `
        varying vec2 vUv;
        void main() {
          vUv = uv;
          gl_Position = projectionMatrix * modelViewMatrix * vec4(position, 1.0);
        }
      `,
      fragmentShader: `
        uniform float uTime;
        uniform vec3 uDeep;
        uniform vec3 uShallow;
        uniform vec3 uFoam;
        varying vec2 vUv;
        void main() {
          float w1 = sin(vUv.x * 90.0 + uTime * 2.1 + sin(vUv.y * 12.0)) * 0.5 + 0.5;
          float w2 = cos(vUv.x * 160.0 - uTime * 1.4 + vUv.y * 28.0) * 0.5 + 0.5;
          float wave = w1 * 0.6 + w2 * 0.4;
          vec3 col = mix(uDeep, uShallow, wave * 0.78);
          float shimmer = smoothstep(0.84, 0.99, wave);
          col = mix(col, uFoam, shimmer * 0.55);
          float edge = smoothstep(0.42, 0.5, abs(vUv.y - 0.5));
          col = mix(col, uFoam, edge * 0.35);
          gl_FragColor = vec4(col, 1.0);
        }
      `,
    });
    const waterPlane = new THREE.Mesh(new THREE.PlaneGeometry(w + 2, rv.height + 0.4), waterMat);
    waterPlane.rotation.x = -Math.PI / 2;
    waterPlane.position.set(rv.x, -0.04, -rv.y);
    this.scene.add(waterPlane);
  }

  _buildBridges() {
    const deckMat = new THREE.MeshStandardMaterial({ color: 0x334155, roughness: 0.7, metalness: 0.3 });
    const pylonMat = new THREE.MeshStandardMaterial({ color: 0xe2e8f0, roughness: 0.35, metalness: 0.55 });
    const cableMat = new THREE.LineBasicMaterial({ color: 0x38bdf8, transparent: true, opacity: 0.85 });
    const lampMat = new THREE.MeshStandardMaterial({
      color: 0x7dd3fc,
      emissive: 0x38bdf8,
      emissiveIntensity: 1.6,
    });

    for (const br of this.mapData.bridges || []) {
      const grp = new THREE.Group();
      grp.position.set(br.x, 0, -br.y);

      const deck = new THREE.Mesh(new THREE.BoxGeometry(br.width + 0.9, 0.32, br.length + 0.4), deckMat);
      deck.position.y = 0.22;
      deck.castShadow = true;
      deck.receiveShadow = true;
      grp.add(deck);

      for (const sx of [-2.25, 2.25]) {
        const rail = new THREE.Mesh(new THREE.BoxGeometry(0.18, 0.65, br.length), pylonMat);
        rail.position.set(sx, 0.65, 0);
        grp.add(rail);

        const pylon = new THREE.Mesh(new THREE.BoxGeometry(0.42, 8.8, 0.52), pylonMat);
        pylon.position.set(sx, 4.5, 0);
        pylon.castShadow = true;
        grp.add(pylon);

        const topOrb = new THREE.Mesh(new THREE.SphereGeometry(0.28, 12, 12), lampMat);
        topOrb.position.set(sx, 9.1, 0);
        grp.add(topOrb);

        const pts = [];
        for (const anchorZ of [-5.2, -3.4, -1.7, 1.7, 3.4, 5.2]) {
          pts.push(new THREE.Vector3(sx, 8.3, 0));
          pts.push(new THREE.Vector3(sx, 0.85, anchorZ));
        }
        grp.add(new THREE.LineSegments(new THREE.BufferGeometry().setFromPoints(pts), cableMat));
      }

      const crossbar = new THREE.Mesh(new THREE.BoxGeometry(4.8, 0.38, 0.38), pylonMat);
      crossbar.position.set(0, 7.9, 0);
      grp.add(crossbar);

      this.scene.add(grp);
    }
  }

  _buildRoadsAndNodes() {
    const roadMat = new THREE.MeshStandardMaterial({
      color: DAYLIGHT.roadColor,
      roughness: 0.85,
      metalness: 0.08,
    });
    const blockedRoadMat = new THREE.MeshStandardMaterial({
      color: 0x5c232d,
      roughness: 0.85,
      metalness: 0.08,
    });
    const dashMat = new THREE.MeshBasicMaterial({
      color: 0xe2e8f0,
      transparent: true,
      opacity: 0.5,
    });

    for (const edge of this.mapData.graph.edges) {
      const nu = this.nodeById[edge.u];
      const nv = this.nodeById[edge.v];
      if (!nu || !nv) continue;

      const dx = nv.x - nu.x;
      const dy = nv.y - nu.y;
      const len = Math.hypot(dx, dy);
      const cx = (nu.x + nv.x) / 2;
      const cy = (nu.y + nv.y) / 2;
      const horizontal = Math.abs(dx) >= Math.abs(dy);

      const roadW = 3.9;
      const geo = horizontal
        ? new THREE.BoxGeometry(len + roadW, 0.12, roadW)
        : new THREE.BoxGeometry(roadW, 0.12, len + roadW);
      const hasBarrier = (edge.barrier_ids || []).length > 0;
      const mesh = new THREE.Mesh(geo, hasBarrier ? blockedRoadMat : roadMat);
      mesh.position.set(cx, 0.34, -cy);
      mesh.receiveShadow = true;
      this.scene.add(mesh);

      const dashCount = Math.max(1, Math.floor(len / 4.5));
      for (let i = 0; i < dashCount; i++) {
        const t = (i + 0.5) / dashCount;
        const px = nu.x + dx * t;
        const py = nu.y + dy * t;
        const dGeo = horizontal
          ? new THREE.PlaneGeometry(1.7, 0.16)
          : new THREE.PlaneGeometry(0.16, 1.7);
        dGeo.rotateX(-Math.PI / 2);
        const dMesh = new THREE.Mesh(dGeo, dashMat);
        dMesh.position.set(px, 0.415, -py);
        this.scene.add(dMesh);
      }
    }

    const nodeGeo = new THREE.CylinderGeometry(0.55, 0.55, 0.08, 16);
    const nodeMat = new THREE.MeshStandardMaterial({
      color: 0x38bdf8,
      emissive: 0x0ea5e9,
      emissiveIntensity: 0.45,
    });
    for (const node of this.mapData.graph.nodes) {
      const m = new THREE.Mesh(nodeGeo, nodeMat);
      m.position.set(node.x, 0.41, -node.y);
      this.scene.add(m);
    }
  }

  _buildRotoHQ() {
    const hq = this.mapData.roto_hq;
    if (!hq) return;
    const grp = new THREE.Group();
    grp.position.set(hq.x, 0, -hq.y);

    const plazaMat = new THREE.MeshStandardMaterial({ color: 0x64748b, roughness: 0.65, metalness: 0.2 });
    const plaza = new THREE.Mesh(new THREE.BoxGeometry(27.6, 0.32, 27.6), plazaMat);
    plaza.position.y = 0.28;
    plaza.receiveShadow = true;
    grp.add(plaza);

    const cyanGlow = new THREE.MeshStandardMaterial({
      color: 0x38bdf8,
      emissive: 0x06d6ff,
      emissiveIntensity: 1.6,
    });
    const borderLines = new THREE.LineSegments(
      new THREE.EdgesGeometry(new THREE.BoxGeometry(26.6, 0.25, 26.6)),
      new THREE.LineBasicMaterial({ color: 0x06d6ff })
    );
    borderLines.position.y = 0.55;
    grp.add(borderLines);

    const hqTex = createWindowTextures(["#38bdf8", "#7dd3fc", "#e0f2fe"], "#0f2138", 999);
    const glassMat = new THREE.MeshStandardMaterial({
      map: hqTex.map,
      emissiveMap: hqTex.emissiveMap,
      emissive: new THREE.Color(0x38bdf8),
      emissiveIntensity: DAYLIGHT.windowEmissive,
      roughness: 0.18,
      metalness: 0.72,
    });

    const podium = new THREE.Mesh(new THREE.BoxGeometry(17.5, 9.5, 13.5), glassMat);
    podium.position.y = 5.1;
    podium.castShadow = true;
    podium.receiveShadow = true;
    grp.add(podium);

    const midTower = new THREE.Mesh(new THREE.BoxGeometry(12.2, 16.0, 9.4), glassMat);
    midTower.position.y = 17.5;
    midTower.castShadow = true;
    grp.add(midTower);

    const crown = new THREE.Mesh(new THREE.BoxGeometry(7.2, 8.5, 6.2), glassMat);
    crown.position.y = 29.5;
    crown.castShadow = true;
    grp.add(crown);

    for (const hLevel of [9.9, 25.6, 33.8]) {
      const wScale = hLevel < 12 ? 17.8 : hLevel < 28 ? 12.5 : 7.5;
      const dScale = hLevel < 12 ? 13.8 : hLevel < 28 ? 9.7 : 6.5;
      const band = new THREE.Mesh(new THREE.BoxGeometry(wScale, 0.35, dScale), cyanGlow);
      band.position.y = hLevel;
      grp.add(band);
    }

    const spire = new THREE.Mesh(
      new THREE.CylinderGeometry(0.12, 0.38, 9.5, 12),
      new THREE.MeshStandardMaterial({ color: 0xe2e8f0, metalness: 0.8, roughness: 0.2 })
    );
    spire.position.y = 38.5;
    grp.add(spire);

    const beacon = new THREE.Mesh(new THREE.SphereGeometry(0.6, 16, 16), cyanGlow);
    beacon.position.y = 43.4;
    grp.add(beacon);

    const holoGeo = new THREE.TorusGeometry(6.8, 0.18, 12, 48);
    holoGeo.rotateX(Math.PI / 2);
    this.rotoHoloRing = new THREE.Mesh(holoGeo, cyanGlow);
    this.rotoHoloRing.position.y = 35.2;
    grp.add(this.rotoHoloRing);

    const label = createLabelSprite("ROTO HQ", "rgba(6, 28, 52, 0.92)", "#06d6ff", "#e0f2fe");
    label.scale.set(14, 4.4, 1);
    label.position.y = 46.5;
    grp.add(label);

    this.scene.add(grp);
  }

  _buildParks() {
    const curbMat = new THREE.MeshStandardMaterial({ color: 0x94a3b8, roughness: 0.8 });
    const grassMat = new THREE.MeshStandardMaterial({ color: 0x228b45, roughness: 0.9 });
    const pathMat = new THREE.MeshStandardMaterial({ color: 0xcbd5e1, roughness: 0.82 });
    const waterMat = new THREE.MeshStandardMaterial({
      color: 0x38bdf8,
      emissive: 0x0284c7,
      emissiveIntensity: 0.8,
      roughness: 0.1,
      metalness: 0.3,
    });

    for (const pk of this.mapData.parks || []) {
      const grp = new THREE.Group();
      grp.position.set(pk.x, 0, -pk.y);

      const curb = new THREE.Mesh(new THREE.BoxGeometry(pk.width + 1.2, 0.24, pk.height + 1.2), curbMat);
      curb.position.y = 0.25;
      curb.receiveShadow = true;
      grp.add(curb);

      const lawn = new THREE.Mesh(new THREE.BoxGeometry(pk.width, 0.12, pk.height), grassMat);
      lawn.position.y = 0.36;
      lawn.receiveShadow = true;
      grp.add(lawn);

      const p1 = new THREE.Mesh(new THREE.BoxGeometry(pk.width, 0.05, 2.1), pathMat);
      p1.position.y = 0.43;
      const p2 = new THREE.Mesh(new THREE.BoxGeometry(2.1, 0.05, pk.height), pathMat);
      p2.position.y = 0.43;
      grp.add(p1, p2);

      const basin = new THREE.Mesh(new THREE.CylinderGeometry(2.8, 3.0, 0.55, 24), curbMat);
      basin.position.y = 0.62;
      grp.add(basin);

      const pool = new THREE.Mesh(new THREE.CylinderGeometry(2.4, 2.4, 0.2, 24), waterMat);
      pool.position.y = 0.82;
      grp.add(pool);

      const jet = new THREE.Mesh(new THREE.ConeGeometry(0.75, 2.4, 16), waterMat);
      jet.position.y = 1.9;
      grp.add(jet);
      this.fountainJets.push(jet);

      this.scene.add(grp);
    }
  }

  _buildBuildings() {
    const palettes = [
      createWindowTextures(["#38bdf8", "#7dd3fc", "#e0f2fe"], "#334e68", 11),
      createWindowTextures(["#fde68a", "#fbbf24", "#fef3c7"], "#4a5568", 27),
      createWindowTextures(["#a5b4fc", "#60a5fa", "#c4b5fd"], "#3c486b", 43),
    ];

    const mats = palettes.map((tex, idx) =>
      new THREE.MeshStandardMaterial({
        map: tex.map,
        emissiveMap: tex.emissiveMap,
        emissive: new THREE.Color(idx === 1 ? 0xffd27d : idx === 2 ? 0x818cf8 : 0x38bdf8),
        emissiveIntensity: DAYLIGHT.windowEmissive,
        roughness: idx === 0 ? 0.28 : 0.48,
        metalness: idx === 0 ? 0.5 : 0.25,
      })
    );

    const roofMat = new THREE.MeshStandardMaterial({ color: 0x475569, roughness: 0.78, metalness: 0.2 });
    const padMat = new THREE.MeshStandardMaterial({ color: 0x64748b, roughness: 0.88 });
    const redBeaconMat = new THREE.MeshStandardMaterial({
      color: 0xff3b3b,
      emissive: 0xff2222,
      emissiveIntensity: 2.0,
    });

    for (const bl of this.mapData.buildings || []) {
      const r = hashSeed(`${bl.x}_${bl.y}_${bl.model}`);
      const mat = mats[Math.floor(r * 100) % mats.length];
      const scale = bl.scale || 3.0;

      const bw = 5.4 + r * 1.9;
      const bd = 5.4 + ((r * 13) % 1) * 1.9;
      const bh = bl.is_skyscraper
        ? 18.0 + (scale - 2.8) * 12.0 + r * 14.0
        : 6.2 + (scale - 2.6) * 4.5 + r * 6.5;

      const grp = new THREE.Group();
      grp.position.set(bl.x, 0, -bl.y);

      const pad = new THREE.Mesh(new THREE.BoxGeometry(7.6, 0.16, 7.6), padMat);
      pad.position.y = 0.36;
      pad.receiveShadow = true;
      grp.add(pad);

      const shaft = new THREE.Mesh(new THREE.BoxGeometry(bw, bh, bd), [
        mat, mat, roofMat, roofMat, mat, mat,
      ]);
      shaft.position.y = 0.44 + bh / 2;
      shaft.castShadow = true;
      shaft.receiveShadow = true;
      grp.add(shaft);

      if (bl.is_skyscraper) {
        const tierH = 3.2 + r * 3.5;
        const tier = new THREE.Mesh(new THREE.BoxGeometry(bw * 0.65, tierH, bd * 0.65), [
          mat, mat, roofMat, roofMat, mat, mat,
        ]);
        tier.position.y = 0.44 + bh + tierH / 2;
        grp.add(tier);

        const ant = new THREE.Mesh(new THREE.CylinderGeometry(0.08, 0.14, 3.6, 6), roofMat);
        ant.position.y = 0.44 + bh + tierH + 1.8;
        grp.add(ant);

        const dot = new THREE.Mesh(new THREE.SphereGeometry(0.22, 8, 8), redBeaconMat.clone());
        dot.position.y = 0.44 + bh + tierH + 3.65;
        grp.add(dot);
        this.aviationBeacons.push({ mesh: dot, phase: r * Math.PI * 2 });
      } else if (r > 0.45) {
        const ac = new THREE.Mesh(new THREE.BoxGeometry(1.6, 0.85, 1.3), roofMat);
        ac.position.set((r - 0.5) * 2.0, 0.44 + bh + 0.42, (0.5 - r) * 1.5);
        grp.add(ac);
      }

      this.scene.add(grp);
    }
  }

  _buildTrees() {
    const trees = this.mapData.trees || [];
    if (!trees.length) return;

    const trunkGeo = new THREE.CylinderGeometry(0.16, 0.24, 1.7, 7);
    const trunkMat = new THREE.MeshStandardMaterial({ color: 0x5c3a21, roughness: 0.92 });
    const crown1Geo = new THREE.DodecahedronGeometry(1.35, 1);
    const crown2Geo = new THREE.DodecahedronGeometry(0.95, 1);
    const crownMat = new THREE.MeshStandardMaterial({ color: 0x228b45, roughness: 0.85 });

    const trunks = new THREE.InstancedMesh(trunkGeo, trunkMat, trees.length);
    const crowns1 = new THREE.InstancedMesh(crown1Geo, crownMat, trees.length);
    const crowns2 = new THREE.InstancedMesh(crown2Geo, crownMat, trees.length);
    crowns1.castShadow = true;

    const dummy = new THREE.Object3D();
    const color = new THREE.Color();

    trees.forEach((tr, i) => {
      const r = hashSeed(`tree_${i}_${tr.x}_${tr.y}`);
      const s = 0.85 + r * 0.55;

      dummy.position.set(tr.x, 0.35 + 0.85 * s, -tr.y);
      dummy.scale.set(s, s, s);
      dummy.rotation.set(0, r * Math.PI * 2, 0);
      dummy.updateMatrix();
      trunks.setMatrixAt(i, dummy.matrix);

      dummy.position.set(tr.x, 0.35 + 2.25 * s, -tr.y);
      dummy.scale.set(s, s * 0.95, s);
      dummy.updateMatrix();
      crowns1.setMatrixAt(i, dummy.matrix);

      dummy.position.set(tr.x + 0.4 * s, 0.35 + 3.0 * s, -tr.y - 0.25 * s);
      dummy.scale.set(s * 0.85, s * 0.85, s * 0.85);
      dummy.updateMatrix();
      crowns2.setMatrixAt(i, dummy.matrix);

      color.setHSL(0.35 + (r - 0.5) * 0.05, 0.56, 0.32 + r * 0.14);
      crowns1.setColorAt(i, color);
      color.offsetHSL(0.01, 0.04, 0.05);
      crowns2.setColorAt(i, color);
    });

    this.scene.add(trunks, crowns1, crowns2);
  }

  _buildVehicles() {
    const vehicles = this.mapData.vehicles || [];
    if (!vehicles.length) return;

    const palette = {
      taxi: 0xfacc15,
      police: 0x3b82f6,
      ambulance: 0xf8fafc,
      truck: 0x94a3b8,
      delivery: 0xfb923c,
      van: 0xe2e8f0,
      "sedan-sports": 0xef4444,
      "hatchback-sports": 0x22c55e,
      "suv-luxury": 0x6366f1,
    };

    const glassMat = new THREE.MeshStandardMaterial({ color: 0x1e293b, roughness: 0.18, metalness: 0.7 });

    for (const v of vehicles) {
      const grp = new THREE.Group();
      grp.position.set(v.x, 0.42, -v.y);
      grp.rotation.y = v.rotation_z || 0;

      const isBig = v.model === "truck" || v.model === "delivery" || v.model === "ambulance";
      const col = palette[v.model] || (hashSeed(`${v.x}_${v.y}`) > 0.5 ? 0x38bdf8 : 0xe2e8f0);
      const bodyMat = new THREE.MeshStandardMaterial({ color: col, roughness: 0.35, metalness: 0.4 });

      const len = isBig ? 3.2 : 2.4;
      const wid = isBig ? 1.35 : 1.15;
      const hgt = isBig ? 1.1 : 0.65;

      const body = new THREE.Mesh(new THREE.BoxGeometry(wid, hgt, len), bodyMat);
      body.position.y = hgt / 2 + 0.18;
      body.castShadow = true;
      grp.add(body);

      if (!isBig) {
        const cabin = new THREE.Mesh(new THREE.BoxGeometry(wid * 0.86, 0.5, len * 0.54), glassMat);
        cabin.position.set(0, hgt + 0.4, -0.08);
        grp.add(cabin);
      }

      this.scene.add(grp);
    }
  }

  _buildStationsAndRobots() {
    const padMat = new THREE.MeshStandardMaterial({ color: 0x1e293b, roughness: 0.6, metalness: 0.3 });
    const archMat = new THREE.MeshStandardMaterial({ color: 0x475569, roughness: 0.35, metalness: 0.65 });

    for (const st of this.mapData.stations || []) {
      const grp = new THREE.Group();
      grp.position.set(st.x, 0, -st.y);

      const glowMat = new THREE.MeshStandardMaterial({
        color: 0x22c55e,
        emissive: 0x10b981,
        emissiveIntensity: 1.2,
      });

      const base = new THREE.Mesh(new THREE.BoxGeometry(st.width + 0.4, 0.25, st.height + 0.4), padMat);
      base.position.y = 0.28;
      base.receiveShadow = true;
      grp.add(base);

      const ringGeo = new THREE.RingGeometry(1.45, 1.85, 32);
      ringGeo.rotateX(-Math.PI / 2);
      const ring = new THREE.Mesh(ringGeo, glowMat);
      ring.position.y = 0.43;
      grp.add(ring);

      const pillarL = new THREE.Mesh(new THREE.BoxGeometry(0.32, 3.2, 0.32), archMat);
      pillarL.position.set(-st.width / 2 + 0.4, 1.8, 0);
      const pillarR = new THREE.Mesh(new THREE.BoxGeometry(0.32, 3.2, 0.32), archMat);
      pillarR.position.set(st.width / 2 - 0.4, 1.8, 0);
      const topBar = new THREE.Mesh(new THREE.BoxGeometry(st.width, 0.32, 0.45), glowMat);
      topBar.position.set(0, 3.45, 0);
      grp.add(pillarL, pillarR, topBar);

      const label = createLabelSprite(st.id.replace("STATION_", "S"), "rgba(6, 40, 24, 0.88)", "#22c55e", "#bbf7d0");
      label.scale.set(6.4, 2.3, 1);
      label.position.y = 5.6;
      grp.add(label);

      const acc = this.nodeById[st.access_node];
      if (acc) {
        const dx = acc.x - st.x;
        const dy = acc.y - st.y;
        const dist = Math.hypot(dx, dy);
        const strip = new THREE.Mesh(
          new THREE.BoxGeometry(Math.abs(dx) > Math.abs(dy) ? dist : 2.6, 0.1, Math.abs(dx) > Math.abs(dy) ? 2.6 : dist),
          padMat
        );
        strip.position.set(dx / 2, 0.32, -dy / 2);
        grp.add(strip);
      }

      this.scene.add(grp);
    }

    for (const rb of this.mapData.robots || []) {
      const colorHex = ROBOT_HEX[rb.id] || 0x06d6ff;
      const robotGroup = this._createRobotMesh(rb.id, colorHex);
      robotGroup.position.copy(w2t(rb.x, rb.y, 0.45));
      robotGroup.rotation.y = rb.rotation_z || 0;
      this.robotMeshes[rb.id] = robotGroup;
      this.robotTargets[rb.id] = robotGroup.position.clone();
      this.scene.add(robotGroup);
    }
  }

  _createRobotMesh(robotId, accentHex) {
    const group = new THREE.Group();
    const chassisMat = new THREE.MeshStandardMaterial({ color: 0x0f172a, roughness: 0.4, metalness: 0.6 });
    const shellMat = new THREE.MeshStandardMaterial({ color: 0xf8fafc, roughness: 0.25, metalness: 0.25 });
    const accentMat = new THREE.MeshStandardMaterial({
      color: accentHex,
      emissive: accentHex,
      emissiveIntensity: 1.5,
    });
    const wheelMat = new THREE.MeshStandardMaterial({ color: 0x1e293b, roughness: 0.85 });

    const chassis = new THREE.Mesh(new THREE.BoxGeometry(2.5, 0.55, 1.55), chassisMat);
    chassis.position.y = 0.52;
    chassis.castShadow = true;
    group.add(chassis);

    const shell = new THREE.Mesh(new THREE.BoxGeometry(2.15, 0.62, 1.42), shellMat);
    shell.position.set(-0.08, 1.05, 0);
    shell.castShadow = true;
    group.add(shell);

    const visor = new THREE.Mesh(new THREE.BoxGeometry(0.16, 0.28, 1.2), accentMat);
    visor.position.set(1.06, 1.08, 0);
    group.add(visor);

    for (const sz of [-0.74, 0.74]) {
      const strip = new THREE.Mesh(new THREE.BoxGeometry(1.9, 0.14, 0.08), accentMat);
      strip.position.set(-0.05, 0.96, sz);
      group.add(strip);
    }

    const lidar = new THREE.Mesh(new THREE.CylinderGeometry(0.28, 0.34, 0.36, 16), accentMat);
    lidar.position.set(0.45, 1.52, 0);
    group.add(lidar);

    const wheelGeo = new THREE.CylinderGeometry(0.38, 0.38, 0.28, 14);
    wheelGeo.rotateX(Math.PI / 2);
    for (const wx of [-0.78, 0.78]) {
      for (const wz of [-0.84, 0.84]) {
        const w = new THREE.Mesh(wheelGeo, wheelMat);
        w.position.set(wx, 0.38, wz);
        group.add(w);
      }
    }

    const tagHex = `#${accentHex.toString(16).padStart(6, "0")}`;
    const label = createLabelSprite(robotId.replace("ROBOT_", "R"), "rgba(15, 23, 42, 0.88)", tagHex, "#ffffff");
    label.scale.set(4.8, 1.8, 1);
    label.position.y = 3.2;
    group.add(label);

    return group;
  }

  _buildBatteryDepots() {
    const padMat = new THREE.MeshStandardMaterial({ color: 0x332727, roughness: 0.65, metalness: 0.2 });
    const hubMat = new THREE.MeshStandardMaterial({ color: 0x475569, roughness: 0.4, metalness: 0.55 });
    const orangeGlow = new THREE.MeshStandardMaterial({
      color: 0xf97316,
      emissive: 0xff5a1f,
      emissiveIntensity: 1.4,
    });
    const coreGlow = new THREE.MeshStandardMaterial({
      color: 0x4ade80,
      emissive: 0x22ff7a,
      emissiveIntensity: 1.6,
    });

    for (const dp of this.mapData.battery_depots || []) {
      const grp = new THREE.Group();
      grp.position.set(dp.x, 0, -dp.y);

      const base = new THREE.Mesh(new THREE.BoxGeometry(dp.width, 0.28, dp.height), padMat);
      base.position.y = 0.28;
      base.receiveShadow = true;
      grp.add(base);

      const edges = new THREE.LineSegments(
        new THREE.EdgesGeometry(new THREE.BoxGeometry(dp.width + 0.1, 0.32, dp.height + 0.1)),
        new THREE.LineBasicMaterial({ color: 0xf97316 })
      );
      edges.position.y = 0.32;
      grp.add(edges);

      const shelter = new THREE.Mesh(new THREE.BoxGeometry(dp.width * 0.52, 3.6, dp.height * 0.56), hubMat);
      shelter.position.y = 2.1;
      shelter.castShadow = true;
      grp.add(shelter);

      const canopy = new THREE.Mesh(new THREE.BoxGeometry(dp.width * 0.72, 0.35, dp.height * 0.74), orangeGlow);
      canopy.position.y = 4.05;
      grp.add(canopy);

      const capGroup = new THREE.Group();
      capGroup.position.y = 5.9;
      const capBody = new THREE.Mesh(new THREE.CylinderGeometry(0.68, 0.68, 1.9, 16), coreGlow);
      const capTop = new THREE.Mesh(new THREE.CylinderGeometry(0.35, 0.35, 0.28, 12), hubMat);
      capTop.position.y = 1.05;
      capGroup.add(capBody, capTop);
      grp.add(capGroup);
      this.depotCapsules.push({ mesh: capGroup, baseY: 5.9, phase: dp.x * 0.1 + dp.y * 0.1 });

      const label = createLabelSprite(
        dp.id.replace("BATTERY_DEPOT_", "DEPOT "),
        "rgba(48, 18, 8, 0.9)",
        "#f97316",
        "#ffedd5"
      );
      label.scale.set(9.2, 2.8, 1);
      label.position.y = 8.8;
      grp.add(label);

      const acc = this.nodeById[dp.access_node];
      if (acc) {
        const dx = acc.x - dp.x;
        const dy = acc.y - dp.y;
        const dist = Math.hypot(dx, dy);
        const strip = new THREE.Mesh(
          new THREE.BoxGeometry(Math.abs(dx) > Math.abs(dy) ? dist : 2.8, 0.1, Math.abs(dx) > Math.abs(dy) ? 2.8 : dist),
          padMat
        );
        strip.position.set(dx / 2, 0.32, -dy / 2);
        grp.add(strip);
      }

      this.scene.add(grp);
    }
  }

  _buildBarriers() {
    const postMat = new THREE.MeshStandardMaterial({ color: 0x334155, roughness: 0.4, metalness: 0.7 });
    const stripeMat = new THREE.MeshStandardMaterial({
      color: 0xef4444,
      emissive: 0xdc2626,
      emissiveIntensity: 1.2,
    });

    for (const br of this.mapData.barriers || []) {
      const grp = new THREE.Group();
      grp.position.set(br.x, 0.4, -br.y);
      const isNS = Math.abs(Math.sin(br.rotation_z || 0)) > 0.7;
      grp.rotation.y = isNS ? Math.PI / 2 : 0;

      const p1 = new THREE.Mesh(new THREE.CylinderGeometry(0.16, 0.22, 1.5, 10), postMat);
      p1.position.set(0, 0.75, -1.65);
      const p2 = new THREE.Mesh(new THREE.CylinderGeometry(0.16, 0.22, 1.5, 10), postMat);
      p2.position.set(0, 0.75, 1.65);
      const bar = new THREE.Mesh(new THREE.BoxGeometry(0.28, 0.52, 3.6), stripeMat);
      bar.position.set(0, 1.0, 0);

      const wallMat = new THREE.MeshBasicMaterial({
        color: 0xff2a3c,
        transparent: true,
        opacity: 0.36,
        side: THREE.DoubleSide,
      });
      const wall = new THREE.Mesh(new THREE.PlaneGeometry(3.5, 2.2), wallMat);
      wall.rotation.y = Math.PI / 2;
      wall.position.set(0, 1.3, 0);

      const bMat = new THREE.MeshStandardMaterial({
        color: 0xff4444,
        emissive: 0xff1111,
        emissiveIntensity: 2.2,
      });
      const b1 = new THREE.Mesh(new THREE.SphereGeometry(0.24, 10, 10), bMat);
      b1.position.set(0, 1.68, -1.65);
      const b2 = new THREE.Mesh(new THREE.SphereGeometry(0.24, 10, 10), bMat);
      b2.position.set(0, 1.68, 1.65);
      this.barrierBeacons.push(bMat);

      const label = createLabelSprite(br.id.replace("BARRIER_", "B"), "rgba(56, 10, 14, 0.9)", "#ef4444", "#fecaca");
      label.scale.set(4.5, 1.7, 1);
      label.position.set(0, 3.4, 0);

      grp.add(p1, p2, bar, wall, b1, b2, label);
      this.scene.add(grp);
    }
  }

  updateRobots(robotsState = []) {
    for (const r of robotsState) {
      const target = w2t(r.x, r.y, 0.45);
      this.robotTargets[r.robot_id] = target;

      if (this.routeLines[r.robot_id]) {
        this.scene.remove(this.routeLines[r.robot_id]);
        this.routeLines[r.robot_id].geometry.dispose();
        delete this.routeLines[r.robot_id];
      }
      if (Array.isArray(r.route_coords) && r.route_coords.length >= 2) {
        const pts = r.route_coords.map(([wx, wy]) => w2t(wx, wy, 0.9));
        const geo = new THREE.BufferGeometry().setFromPoints(pts);
        const mat = new THREE.LineBasicMaterial({
          color: ROBOT_HEX[r.robot_id] || 0x06d6ff,
          transparent: true,
          opacity: 0.85,
        });
        const line = new THREE.Line(geo, mat);
        this.routeLines[r.robot_id] = line;
        this.scene.add(line);
      }
    }
  }

  // =========================================================================
  // Render Loop (ambient environment + smooth Overview reset + robot motion)
  // =========================================================================
  _startLoop() {
    const clock = new THREE.Clock();
    const tick = () => {
      requestAnimationFrame(tick);
      const dt = Math.min(clock.getDelta(), 0.05);
      const elapsed = clock.elapsedTime;

      if (this.waterUniforms) {
        this.waterUniforms.uTime.value = elapsed;
      }
      if (this.rotoHoloRing) {
        this.rotoHoloRing.rotation.z = elapsed * 0.65;
      }
      for (const cap of this.depotCapsules) {
        cap.mesh.rotation.y = elapsed * 1.4 + cap.phase;
        cap.mesh.position.y = cap.baseY + Math.sin(elapsed * 2.4 + cap.phase) * 0.38;
      }
      for (const jet of this.fountainJets) {
        jet.scale.y = 0.85 + Math.sin(elapsed * 5.0) * 0.22;
      }
      for (const b of this.aviationBeacons) {
        b.mesh.material.emissiveIntensity = Math.sin(elapsed * 3.0 + b.phase) > 0.2 ? 2.4 : 0.2;
      }
      const blink = Math.sin(elapsed * 7.5) > 0 ? 2.5 : 0.4;
      for (const bm of this.barrierBeacons) {
        bm.emissiveIntensity = blink;
      }

      for (const [rid, mesh] of Object.entries(this.robotMeshes)) {
        const target = this.robotTargets[rid];
        if (!target) continue;
        const dx = target.x - mesh.position.x;
        const dz = target.z - mesh.position.z;
        const dist = Math.hypot(dx, dz);
        if (dist > 0.05) {
          mesh.position.lerp(target, Math.min(1, dt * 6.5));
          mesh.rotation.y = Math.atan2(-dz, dx);
        }
      }

      if (this._camTransition) {
        this._camTransition.t += dt * 1.8;
        const ease = 1 - Math.pow(1 - Math.min(1, this._camTransition.t), 3);
        this.camera.position.lerpVectors(
          this._camTransition.startPos,
          this._camTransition.endPos,
          ease
        );
        this.controls.target.lerpVectors(
          this._camTransition.startTarget,
          this._camTransition.endTarget,
          ease
        );
        if (this._camTransition.t >= 1) {
          this._camTransition = null;
        }
      }

      this.controls.update();
      this.composer.render();
    };
    tick();
  }
}
