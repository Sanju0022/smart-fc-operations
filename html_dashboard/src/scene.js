/* Smart FC — realistic 3D warehouse scene (Three.js r160, UMD build bundled in the page).
   Units: metres. Building 120 m x 60 m, interior floor at y = 0 (dock height), yard at y = -1.2.
   Flow (west -> east): inbound docks, receiving, storage racks, pick induction, packing, sortation, outbound docks.
   Everything that changes over time is driven by window.FC_DATA (simulated week). */
(function () {
"use strict";
const T = window.THREE;
const D = window.FC_DATA;
const TAU = Math.PI * 2;
const clamp = (v, a, b) => Math.max(a, Math.min(b, v));
const lerp = (a, b, k) => a + (b - a) * k;
const ease = k => k < .5 ? 4 * k * k * k : 1 - Math.pow(-2 * k + 2, 3) / 2;
const damp = (cur, tgt, lambda, dt) => lerp(cur, tgt, 1 - Math.exp(-lambda * dt));
function rng(seed) { let s = seed >>> 0; return () => { s = (s * 1664525 + 1013904223) >>> 0; return s / 4294967296; }; }

/* ------------------------------------------------------------------ layout constants */
const L = {
  W: 120, Dp: 60, eave: 12, ridge: 14.5, yard: -1.2,
  inDoors: [-12, 0, 12],                 // west wall, z of each inbound door
  outDoors: [-18, -6, 6, 18],            // east wall, one lane per carrier wave
  rackRows: [-24, -18, -12, -6, 0, 6, 12], rackX0: -34, bays: 12, bayW: 3.0,
  levels: [0.02, 1.67, 3.17, 4.67], beamY: [1.55, 3.05, 4.55],
  indX: 5.2, mainZ: 18.6, benchZ: 17.1, packerZ: 16.2, takeZ: 14.9, benchX: [12.6, 14.6, 16.6, 18.6, 20.6, 22.6, 24.6, 26.6, 28.6, 30.6], bridgeX: 10.5,
  sorter: { x0: 34, x1: 46, z0: -22, z1: 19.5 }, laneX0: 48, laneX1: 58,
  entrance: new T.Vector3(-30, 0, 31), charge: new T.Vector3(-41, 0, 25.5),
};
L.aisles = [-27, -21, -15, -9, -3, 3, 9, 15];
L.rackX1 = L.rackX0 + L.bays * L.bayW;

/* ------------------------------------------------------------------ procedural textures */
function canvasTex(w, h, draw, repeat) {
  const c = document.createElement("canvas"); c.width = w; c.height = h;
  draw(c.getContext("2d"), w, h);
  const t = new T.CanvasTexture(c); t.colorSpace = T.SRGBColorSpace; t.anisotropy = 8;
  if (repeat) { t.wrapS = t.wrapT = T.RepeatWrapping; t.repeat.set(repeat[0], repeat[1]); }
  return t;
}
function noise(g, w, h, n, a, cols) { const r = rng(7); for (let i = 0; i < n; i++) { g.fillStyle = cols[(r() * cols.length) | 0]; g.globalAlpha = a * r(); g.fillRect(r() * w, r() * h, 1 + r() * 2, 1 + r() * 2); } g.globalAlpha = 1; }
const W2C = (x, z, W, H) => [(x + 60) / 120 * W, (z + 30) / 60 * H];

function floorTexture() {
  return canvasTex(4096, 2048, (g, W, H) => {
    const px = W / 120;
    g.fillStyle = "#a4a49f"; g.fillRect(0, 0, W, H);
    const grd = g.createRadialGradient(W / 2, H / 2, 50, W / 2, H / 2, W * 0.7);
    grd.addColorStop(0, "rgba(255,255,255,0.06)"); grd.addColorStop(1, "rgba(0,0,0,0.10)"); g.fillStyle = grd; g.fillRect(0, 0, W, H);
    noise(g, W, H, 90000, 0.25, ["#8f8f8a", "#b5b5b0", "#7d7d78"]);
    g.strokeStyle = "rgba(60,60,58,0.35)"; g.lineWidth = 2;
    for (let x = 0; x <= 120; x += 6) { g.beginPath(); g.moveTo(x * px, 0); g.lineTo(x * px, H); g.stroke(); }
    for (let z = 0; z <= 60; z += 6) { g.beginPath(); g.moveTo(0, z * px); g.lineTo(W, z * px); g.stroke(); }
    const rect = (x0, z0, x1, z1, fill, stroke, lw) => { const [a, b] = W2C(x0, z0, W, H), [c, d] = W2C(x1, z1, W, H);
      if (fill) { g.fillStyle = fill; g.fillRect(a, b, c - a, d - b); } if (stroke) { g.strokeStyle = stroke; g.lineWidth = lw || 6; g.strokeRect(a, b, c - a, d - b); } };
    const hatch = (x0, z0, x1, z1, col) => { const [a, b] = W2C(x0, z0, W, H), [c, d] = W2C(x1, z1, W, H);
      g.save(); g.beginPath(); g.rect(a, b, c - a, d - b); g.clip(); g.strokeStyle = col; g.lineWidth = 8;
      for (let s = -2000; s < 4000; s += 40) { g.beginPath(); g.moveTo(a + s, b); g.lineTo(a + s + (d - b), d); g.stroke(); } g.restore(); };
    const label = (txt, x, z, size, col, rot) => { const [a, b] = W2C(x, z, W, H); g.save(); g.translate(a, b); g.rotate(rot || 0);
      g.font = `800 ${size * px}px system-ui, sans-serif`; g.fillStyle = col || "rgba(255,255,255,0.85)"; g.textAlign = "center"; g.textBaseline = "middle"; g.fillText(txt, 0, 0); g.restore(); };
    // inbound staging lanes
    for (const z of L.inDoors) { rect(-59.5, z - 2.2, -46, z + 2.2, "rgba(42,120,214,0.10)", "#f2c200", 7); label("IN " + (L.inDoors.indexOf(z) + 1), -52.5, z, 1.4, "rgba(242,194,0,0.9)"); }
    // outbound lanes
    for (const z of L.outDoors) { rect(L.laneX0, z - 2.6, 59.5, z + 2.6, "rgba(25,158,112,0.10)", "#f2c200", 7); }
    // forklift cross aisle + pedestrian walkways
    rect(-44, -29.5, -36.5, 22, null, "#f2c200", 6);
    g.setLineDash([30, 20]); rect(-36, 23, 40, 29.2, "rgba(25,158,112,0.16)", "#ffffff", 4); g.setLineDash([]);
    for (const zr of L.rackRows) rect(L.rackX0 - 0.3, zr - 1.4, L.rackX1 + 0.3, zr + 1.4, "rgba(0,0,0,0.10)", "#f2c200", 5);
    hatch(-44, 23.5, -37.5, 29.2, "rgba(242,194,0,0.35)");       // forklift charging
    hatch(7.5, -29.3, 11.5, -16, "rgba(42,120,214,0.20)");          // order backlog tote wall
    rect(L.sorter.x0 - 1.5, L.sorter.z0 - 1.5, L.sorter.x1 + 1.5, L.sorter.z1 + 1.5, "rgba(98,80,214,0.08)", "#f2c200", 5);
    label("RECEIVING", -51, -25, 2.2); label("STORAGE", -16, 19.5, 2.6); label("PICK", 2.6, -18.5, 1.6, null, -Math.PI / 2);
    label("PACKING", 21, 22.4, 1.6); label("SORTATION", 40, -26.5, 2.2); label("SHIPPING", 53, -25.5, 2.2);
    label("ORDER BACKLOG", 9.5, -14.8, 0.9, "rgba(255,255,255,0.8)"); label("CHARGING", -40.7, 22.8, 0.9, "rgba(242,194,0,0.9)");
    label("WALKWAY", 4, 26.2, 1.2, "rgba(255,255,255,0.75)");
    L.outDoors.forEach((z, i) => label(["10:00", "14:00", "18:00", "21:30"][i], 53, z, 1.5, "rgba(25,200,140,0.9)"));
  });
}
function asphaltTexture() {
  return canvasTex(512, 512, (g, W, H) => { g.fillStyle = "#3a3b3d"; g.fillRect(0, 0, W, H); noise(g, W, H, 26000, 0.35, ["#2a2b2d", "#4a4b4e", "#55565a"]); }, [40, 40]);
}
function grassTexture() {
  return canvasTex(512, 512, (g, W, H) => { g.fillStyle = "#c2ad84"; g.fillRect(0, 0, W, H); noise(g, W, H, 30000, 0.45, ["#b39c72", "#d2bf99", "#a8946d"]); }, [70, 70]);
}
function claddingTexture() {
  return canvasTex(512, 256, (g, W, H) => { g.fillStyle = "#c9ccd0"; g.fillRect(0, 0, W, H);
    for (let x = 0; x < W; x += 16) { const gr = g.createLinearGradient(x, 0, x + 16, 0); gr.addColorStop(0, "#b3b7bc"); gr.addColorStop(.5, "#e1e3e6"); gr.addColorStop(1, "#aeb2b7"); g.fillStyle = gr; g.fillRect(x, 0, 16, H); }
    g.fillStyle = "rgba(42,120,214,0.9)"; g.fillRect(0, H - 14, W, 14); }, [24, 1]);
}
function boxTexture(tint) {
  return canvasTex(256, 256, (g, W, H) => { g.fillStyle = tint; g.fillRect(0, 0, W, H); noise(g, W, H, 3000, 0.25, ["#9a7a4d", "#c7a46e"]);
    g.fillStyle = "rgba(255,255,255,0.18)"; g.fillRect(W * 0.46, 0, W * 0.08, H);
    g.strokeStyle = "rgba(60,40,20,0.35)"; g.lineWidth = 4; for (let i = 1; i < 3; i++) { g.beginPath(); g.moveTo(0, i * H / 3); g.lineTo(W, i * H / 3); g.stroke(); }
    g.fillStyle = "#fff"; g.fillRect(W * 0.12, H * 0.12, W * 0.22, H * 0.12); });
}
function palletTexture() {
  return canvasTex(128, 128, (g, W, H) => { g.fillStyle = "#6b5232"; g.fillRect(0, 0, W, H);
    for (let i = 0; i < 6; i++) { g.fillStyle = i % 2 ? "#b8915a" : "#c49c63"; g.fillRect(0, i * 22 + 2, W, 17); } noise(g, W, H, 800, 0.3, ["#7d6040"]); });
}
function doorTexture() {
  return canvasTex(128, 256, (g, W, H) => { g.fillStyle = "#d9dde2"; g.fillRect(0, 0, W, H);
    for (let y = 0; y < H; y += 32) { g.fillStyle = "#b8bec6"; g.fillRect(0, y, W, 3); }
    g.fillStyle = "#2a78d6"; g.fillRect(W * 0.2, H * 0.58, W * 0.6, 14); });
}
function beltTexture() {
  const t = canvasTex(64, 256, (g, W, H) => { g.fillStyle = "#1f2022"; g.fillRect(0, 0, W, H);
    g.strokeStyle = "#34363a"; g.lineWidth = 5; for (let y = 0; y < H; y += 32) { g.beginPath(); g.moveTo(4, y + 16); g.lineTo(W / 2, y); g.lineTo(W - 4, y + 16); g.stroke(); } }, [1, 10]);
  return t;
}
function trailerTexture(label, color) {
  return canvasTex(1024, 256, (g, W, H) => { g.fillStyle = "#f3f3f1"; g.fillRect(0, 0, W, H);
    for (let x = 0; x < W; x += 24) { g.fillStyle = "rgba(0,0,0,0.04)"; g.fillRect(x, 0, 2, H); }
    g.fillStyle = color; g.fillRect(0, H - 46, W, 30);
    g.font = "800 64px system-ui, sans-serif"; g.fillStyle = "#2b2b2b"; g.fillText(label, 40, 110);
    g.font = "600 30px system-ui, sans-serif"; g.fillStyle = "#666"; g.fillText("SMART FC · SIMULATED", 42, 160); });
}
function parcelTexture() {
  return canvasTex(128, 128, (g, W, H) => { g.fillStyle = "#c9a878"; g.fillRect(0, 0, W, H); noise(g, W, H, 900, 0.25, ["#b08f60", "#d8ba8c"]);
    g.fillStyle = "rgba(90,60,30,0.45)"; g.fillRect(0, H * 0.46, W, H * 0.08); g.fillStyle = "#fbfbf8"; g.fillRect(W * 0.14, H * 0.14, W * 0.42, H * 0.24);
    g.fillStyle = "#222"; for (let i = 0; i < 9; i++) g.fillRect(W * 0.18 + i * 5, H * 0.19, i % 3 ? 2 : 3, H * 0.1); });
}
function glowTexture() {
  return canvasTex(128, 128, (g, W, H) => { const r = g.createRadialGradient(W / 2, H / 2, 2, W / 2, H / 2, W / 2); r.addColorStop(0, "rgba(255,244,214,0.20)"); r.addColorStop(0.5, "rgba(255,238,200,0.07)"); r.addColorStop(1, "rgba(255,238,200,0)"); g.fillStyle = r; g.fillRect(0, 0, W, H); });
}
function signTexture(txt, sub, bg) {
  return canvasTex(512, 160, (g, W, H) => { g.fillStyle = bg || "#16324f"; g.fillRect(0, 0, W, H); g.strokeStyle = "#f2c200"; g.lineWidth = 8; g.strokeRect(4, 4, W - 8, H - 8);
    g.fillStyle = "#fff"; g.font = "800 64px system-ui, sans-serif"; g.textAlign = "center"; g.fillText(txt, W / 2, sub ? 78 : 100);
    if (sub) { g.font = "600 30px system-ui, sans-serif"; g.fillStyle = "#cfe0f5"; g.fillText(sub, W / 2, 124); } });
}

/* ------------------------------------------------------------------ geometry helpers */
const M4 = new T.Matrix4(), Q = new T.Quaternion(), E = new T.Euler(), V = new T.Vector3(), Sv = new T.Vector3();
function mat(x, y, z, ry = 0, sx = 1, sy = 1, sz = 1, rx = 0, rz = 0) { E.set(rx, ry, rz); Q.setFromEuler(E); return new T.Matrix4().compose(new T.Vector3(x, y, z), Q, new T.Vector3(sx, sy, sz)); }
class Batch {  // merges many static meshes that share a material into one draw call
  constructor() { this.parts = new Map(); }
  add(key, geo, m) { const g = geo.index ? geo.toNonIndexed() : geo.clone(); g.applyMatrix4(m); (this.parts.get(key) || this.parts.set(key, []).get(key)).push(g); }
  box(key, w, h, d, x, y, z, ry = 0) { this.add(key, BOX, mat(x, y, z, ry, w, h, d)); }
  build(materials, parent, shadows = true) {
    for (const [key, list] of this.parts) {
      let n = 0; for (const g of list) n += g.attributes.position.count;
      const pos = new Float32Array(n * 3), nor = new Float32Array(n * 3), uv = new Float32Array(n * 2); let o = 0;
      for (const g of list) { pos.set(g.attributes.position.array, o * 3); nor.set(g.attributes.normal.array, o * 3);
        if (g.attributes.uv) uv.set(g.attributes.uv.array, o * 2); o += g.attributes.position.count; g.dispose(); }
      const geo = new T.BufferGeometry(); geo.setAttribute("position", new T.BufferAttribute(pos, 3)); geo.setAttribute("normal", new T.BufferAttribute(nor, 3)); geo.setAttribute("uv", new T.BufferAttribute(uv, 2));
      const mesh = new T.Mesh(geo, materials[key]); mesh.castShadow = shadows; mesh.receiveShadow = true; mesh.matrixAutoUpdate = false; parent.add(mesh);
    }
    this.parts.clear();
  }
}
const BOX = new T.BoxGeometry(1, 1, 1), CYL = new T.CylinderGeometry(0.5, 0.5, 1, 18), SPH = new T.SphereGeometry(0.5, 16, 12);
function instanced(geo, material, matrices, cast = true) {
  const m = new T.InstancedMesh(geo, material, Math.max(1, matrices.length)); matrices.forEach((x, i) => m.setMatrixAt(i, x));
  m.count = matrices.length; m.castShadow = cast; m.receiveShadow = true; m.instanceMatrix.needsUpdate = true; return m;
}

/* ------------------------------------------------------------------ the scene object */
const FC = {};
window.FCScene = FC;
FC.L = L;
FC.h = { mat, instanced, BOX, CYL, SPH, Batch, canvasTex, rng, clamp, lerp, ease, damp, trailerTexture };

FC.init = async function (canvas, progress) {
  const R = new T.WebGLRenderer({ canvas, antialias: true, powerPreference: "high-performance" });
  R.setPixelRatio(Math.min(window.devicePixelRatio || 1, 2));
  R.shadowMap.enabled = true; R.shadowMap.type = T.PCFSoftShadowMap;
  R.toneMapping = T.ACESFilmicToneMapping; R.toneMappingExposure = 1.05;
  const scene = new T.Scene();
  const cam = new T.PerspectiveCamera(42, 1, 0.3, 1200);
  FC.R = R; FC.scene = scene; FC.cam = cam;
  const step = async (pct, txt) => { progress && progress(pct, txt); await new Promise(r => requestAnimationFrame(r)); };

  /* materials */
  await step(8, "Painting floors and walls…");
  const MAT = {
    floor: new T.MeshStandardMaterial({ map: floorTexture(), roughness: 0.4, metalness: 0.0 }),
    asphalt: new T.MeshStandardMaterial({ map: asphaltTexture(), roughness: 0.95 }),
    grass: new T.MeshStandardMaterial({ map: grassTexture(), roughness: 1 }),
    concrete: new T.MeshStandardMaterial({ color: 0x9c9b97, roughness: 0.9 }),
    clad: new T.MeshStandardMaterial({ map: claddingTexture(), roughness: 0.55, metalness: 0.25 }),
    steel: new T.MeshStandardMaterial({ color: 0x7d8590, roughness: 0.45, metalness: 0.65 }),
    roofsteel: new T.MeshStandardMaterial({ color: 0xa9b3c0, roughness: 0.55, metalness: 0.4 }),
    darksteel: new T.MeshStandardMaterial({ color: 0x5d6673, roughness: 0.5, metalness: 0.55 }),
    upright: new T.MeshStandardMaterial({ color: 0x1f5fbf, roughness: 0.45, metalness: 0.35 }),
    beam: new T.MeshStandardMaterial({ color: 0xf07c1a, roughness: 0.45, metalness: 0.3 }),
    pallet: new T.MeshStandardMaterial({ map: palletTexture(), roughness: 0.85 }),
    boxOld: new T.MeshStandardMaterial({ map: boxTexture("#b49264"), color: 0xbdbdbd, roughness: 0.8 }),
    boxNew: new T.MeshStandardMaterial({ map: boxTexture("#b49264"), color: 0x9ce0b4, roughness: 0.55, metalness: 0.05 }),
    box: new T.MeshStandardMaterial({ map: boxTexture("#b8925e"), roughness: 0.8 }),
    tote: new T.MeshStandardMaterial({ color: 0x2a78d6, roughness: 0.5 }),
    toteRed: new T.MeshStandardMaterial({ color: 0xd94a3b, roughness: 0.5 }),
    yellow: new T.MeshStandardMaterial({ color: 0xf2c200, roughness: 0.5 }),
    black: new T.MeshStandardMaterial({ color: 0x1b1c1e, roughness: 0.7 }),
    rubber: new T.MeshStandardMaterial({ color: 0x151515, roughness: 0.95 }),
    white: new T.MeshStandardMaterial({ color: 0xf2f2ef, roughness: 0.5 }),
    door: new T.MeshStandardMaterial({ map: doorTexture(), roughness: 0.5, metalness: 0.3 }),
    belt: new T.MeshStandardMaterial({ map: beltTexture(), roughness: 0.8 }),
    glass: new T.MeshStandardMaterial({ color: 0x9fc6e8, roughness: 0.05, metalness: 0.2, transparent: true, opacity: 0.28, depthWrite: false }),
    desk: new T.MeshStandardMaterial({ color: 0xd8d4cc, roughness: 0.6 }),
    screen: new T.MeshStandardMaterial({ color: 0x0f2236, emissive: 0x2a78d6, emissiveIntensity: 0.6, roughness: 0.3 }),
    lamp: new T.MeshStandardMaterial({ color: 0xffffff, emissive: 0xfff4dc, emissiveIntensity: 2.2 }),
    green: new T.MeshStandardMaterial({ color: 0x199e70, roughness: 0.6 }),
    tree: new T.MeshStandardMaterial({ color: 0x3f6b35, roughness: 0.9 }),
    trunk: new T.MeshStandardMaterial({ color: 0x5a4430, roughness: 0.9 }),
    lawn: new T.MeshStandardMaterial({ color: 0x5f7140, roughness: 1 }),
    red: new T.MeshStandardMaterial({ color: 0xc8322a, roughness: 0.5 }),
    vc: new T.MeshStandardMaterial({ vertexColors: true, roughness: 0.62, metalness: 0.08 }),
    paint: new T.MeshStandardMaterial({ vertexColors: true, roughness: 0.34, metalness: 0.5 }),
    glassDark: new T.MeshStandardMaterial({ color: 0x1a2530, roughness: 0.08, metalness: 0.85 }),
    vehLights: new T.MeshBasicMaterial({ vertexColors: true, toneMapped: false }),
    toteW: new T.MeshStandardMaterial({ color: 0xffffff, roughness: 0.5 }),
    parcel: new T.MeshStandardMaterial({ map: parcelTexture(), roughness: 0.8 }),
    boxDamaged: new T.MeshStandardMaterial({ map: boxTexture("#b49264"), color: 0xe08a7c, roughness: 0.8 }),
    cage: new T.MeshStandardMaterial({ color: 0xaab1ba, roughness: 0.35, metalness: 0.8 }),
    car: new T.MeshStandardMaterial({ color: 0xffffff, roughness: 0.3, metalness: 0.6 }),
    pool: new T.MeshBasicMaterial({ map: glowTexture(), transparent: true, depthWrite: false, blending: T.AdditiveBlending, toneMapped: false }),
  };
  FC.envBase = new Map(); for (const m of Object.values(MAT)) if (m.isMeshStandardMaterial) { m.envMapIntensity = m === MAT.floor ? 0.3 : m.metalness > 0.3 ? 1.0 : 0.55; FC.envBase.set(m, m.envMapIntensity); }
  FC.MAT = MAT;
  const root = new T.Group(); scene.add(root); FC.root = root;

  /* lights + sky */
  const hemi = new T.HemisphereLight(0xdfeeff, 0x6b6450, 0.8); scene.add(hemi);
  const sun = new T.DirectionalLight(0xfff2dd, 2.2); sun.castShadow = true; sun.shadow.mapSize.set(2048, 2048);
  Object.assign(sun.shadow.camera, { left: -110, right: 110, top: 80, bottom: -80, near: 10, far: 400 }); sun.shadow.bias = -0.0004; sun.shadow.normalBias = 0.04;
  scene.add(sun); scene.add(sun.target);
  const fill = new T.AmbientLight(0xffffff, 0.25); scene.add(fill);
  scene.fog = new T.Fog(0xbfd6ea, 260, 760);
  FC.lights = { hemi, sun, fill };
  /* sky dome (gradient, sun disc, stars) and an image-based-lighting environment for reflections */
  const skyU = { top: { value: new T.Color(0x3f7fd0) }, horizon: { value: new T.Color(0xcfe4f5) }, sunDir: { value: new T.Vector3(0, 1, 0) }, sunCol: { value: new T.Color(0xfff2d0) }, night: { value: 0 } };
  const dome = new T.Mesh(new T.SphereGeometry(900, 32, 16), new T.ShaderMaterial({ uniforms: skyU, side: T.BackSide, depthWrite: false, fog: false,
    vertexShader: "varying vec3 vDir; void main(){ vDir = normalize(position); gl_Position = projectionMatrix * modelViewMatrix * vec4(position, 1.0); }",
    fragmentShader: `uniform vec3 top; uniform vec3 horizon; uniform vec3 sunDir; uniform vec3 sunCol; uniform float night; varying vec3 vDir;
      float hash(vec2 p){ return fract(sin(dot(p, vec2(127.1, 311.7))) * 43758.5453); }
      void main(){ vec3 d = normalize(vDir); vec3 c = mix(horizon, top, pow(max(d.y, 0.0), 0.5));
        float s = max(dot(d, sunDir), 0.0); c += sunCol * (pow(s, 900.0) * 6.0 + pow(s, 14.0) * 0.22);
        vec2 g = floor(d.xz / (d.y + 0.35) * 150.0); c += vec3(step(0.9965, hash(g)) * night * smoothstep(0.03, 0.35, d.y) * (0.5 + 0.5 * hash(g + 3.1)));
        if (d.y < 0.0) c = mix(c, horizon * 0.75, clamp(-d.y * 8.0, 0.0, 1.0));
        gl_FragColor = vec4(c, 1.0);
        #include <tonemapping_fragment>
        #include <colorspace_fragment>
      }` }));
  dome.frustumCulled = false; dome.renderOrder = -10; scene.add(dome); FC.sky = { dome, u: skyU };
  try { const es = new T.Scene(), eg = new T.SphereGeometry(50, 24, 12), ec = new Float32Array(eg.attributes.position.count * 3), cc = new T.Color();
    for (let i = 0; i < eg.attributes.position.count; i++) { const y = eg.attributes.position.getY(i) / 50; if (y > 0) cc.setRGB(0.5 + 0.5 * (1 - y), 0.68 + 0.3 * (1 - y), 1.0).multiplyScalar(1.15); else cc.setRGB(0.42, 0.4, 0.36).multiplyScalar(1 + y * 0.6); ec.set([cc.r, cc.g, cc.b], i * 3); }
    eg.setAttribute("color", new T.BufferAttribute(ec, 3)); es.add(new T.Mesh(eg, new T.MeshBasicMaterial({ vertexColors: true, side: T.BackSide })));
    for (let i = 0; i < 6; i++) { const b = new T.Mesh(new T.BoxGeometry(30, 0.5, 2.5), new T.MeshBasicMaterial({ color: 0xffffff })); b.position.set(0, 26, -25 + i * 10); es.add(b); }
    const sunBall = new T.Mesh(new T.SphereGeometry(4, 12, 8), new T.MeshBasicMaterial({ color: 0xfff6e0 })); sunBall.position.set(22, 34, 18); sunBall.scale.setScalar(1.6); es.add(sunBall);
    const pm = new T.PMREMGenerator(R); FC.env = pm.fromScene(es, 0.03).texture; scene.environment = FC.env; pm.dispose(); eg.dispose();
  } catch (e) { console.warn("environment map not available", e); }

  /* ground, yards, building slab */
  await step(18, "Laying the yard and building slab…");
  const ground = new T.Mesh(new T.PlaneGeometry(1800, 1800), MAT.grass); ground.rotation.x = -Math.PI / 2; ground.position.y = L.yard - 0.06; ground.receiveShadow = true; root.add(ground);
  const ys = new Batch();
  ys.add("asphalt", new T.PlaneGeometry(1, 1), mat(-88, L.yard - 0.01, 6, 0, 56, 92, 1, -Math.PI / 2));
  ys.add("asphalt", new T.PlaneGeometry(1, 1), mat(88, L.yard - 0.01, 6, 0, 56, 92, 1, -Math.PI / 2));
  ys.add("asphalt", new T.PlaneGeometry(1, 1), mat(0, L.yard - 0.012, 48, 0, 360, 12, 1, -Math.PI / 2));   // perimeter road
  ys.add("asphalt", new T.PlaneGeometry(1, 1), mat(0, L.yard - 0.011, 38.5, 0, 120, 9, 1, -Math.PI / 2));  // car park / apron south
  ys.box("concrete", L.W, 1.2, L.Dp, 0, -0.6, 0);
  // parking + road markings
  for (let i = 0; i < 26; i++) ys.box("white", 0.12, 0.02, 4.5, -58 + i * 4.6, L.yard + 0.005, 37);
  for (let x = -170; x < 170; x += 8) ys.box("white", 3.5, 0.02, 0.18, x, L.yard + 0.005, 48);
  for (const side of [-1, 1]) for (let z = -26; z <= 26; z += 6) ys.box("white", 16, 0.02, 0.14, side * 76, L.yard + 0.005, z + 3);
  const floor = new T.Mesh(new T.PlaneGeometry(L.W, L.Dp), MAT.floor); floor.rotation.x = -Math.PI / 2; floor.position.y = 0.002; floor.receiveShadow = true; root.add(floor);

  /* building structure: portal frames, cladding, doors */
  await step(30, "Raising the steel frame…");
  const frames = []; for (let x = -56; x <= 56; x += 8) frames.push(x);
  const halfSpan = L.Dp / 2, pitch = Math.atan2(L.ridge - L.eave, halfSpan), rafterLen = Math.hypot(halfSpan, L.ridge - L.eave);
  for (const x of frames) {
    for (const s of [-1, 1]) {
      ys.box("darksteel", 0.45, L.eave, 0.7, x, L.eave / 2, s * (halfSpan - 0.4));         // column web+flanges simplified
    }
  }
  // rafters need pitch: build separately as rotated boxes
  const rafter = new Batch();
  for (const x of frames) for (const s of [-1, 1]) rafter.add("roofsteel", BOX, mat(x, (L.eave + L.ridge) / 2 + 0.3, s * halfSpan / 2, 0, 0.22, 0.75, rafterLen, s * pitch));
  // purlins
  for (let k = 0; k <= 10; k++) { const zz = -halfSpan + k * (L.Dp / 10); const yy = L.eave + (L.ridge - L.eave) * (1 - Math.abs(zz) / halfSpan) + 0.85;
    rafter.box("roofsteel", L.W, 0.14, 0.1, 0, yy, zz); }
  // north wall + gables (cladding), south wall upper band (cutaway view), west/east walls with dock openings
  ys.box("clad", L.W, L.eave, 0.25, 0, L.eave / 2, -halfSpan);
  ys.box("clad", L.W, 2.6, 0.25, 0, L.eave - 1.3, halfSpan);
  ys.box("concrete", L.W, 1.0, 0.3, 0, 0.5, halfSpan);
  const wallWithDoors = (x, doors, dw) => {
    const edges = [-halfSpan, ...doors.flatMap(z => [z - dw / 2, z + dw / 2]), halfSpan];
    for (let i = 0; i < edges.length; i += 2) { const a = edges[i], b = edges[i + 1]; ys.box("clad", 0.25, L.eave, b - a, x, L.eave / 2, (a + b) / 2); }
    for (const z of doors) ys.box("clad", 0.25, L.eave - 4.2, dw, x, 4.2 + (L.eave - 4.2) / 2, z);
    for (const z of doors) { ys.box("yellow", 0.3, 4.3, 0.18, x, 2.15, z - dw / 2 - 0.09); ys.box("yellow", 0.3, 4.3, 0.18, x, 2.15, z + dw / 2 + 0.09); }
  };
  wallWithDoors(-60, L.inDoors, 3.6); wallWithDoors(60, L.outDoors, 3.6);
  ys.add("lawn", new T.PlaneGeometry(1, 1), mat(0, L.yard - 0.03, 76, 0, 300, 40, 1, -Math.PI / 2));
  // dock shelters, bumpers, levelers outside each door
  const dockKit = (x, z, s) => {
    ys.box("rubber", 0.9, 0.5, 0.35, x + s * 0.45, -0.45, z - 1.3); ys.box("rubber", 0.9, 0.5, 0.35, x + s * 0.45, -0.45, z + 1.3);
    ys.box("black", 1.0, 4.6, 0.5, x + s * 0.5, 2.2, z - 2.1); ys.box("black", 1.0, 4.6, 0.5, x + s * 0.5, 2.2, z + 2.1); ys.box("black", 1.0, 0.6, 4.7, x + s * 0.5, 4.6, z);
    ys.box("steel", 2.2, 0.08, 3.2, x - s * 1.1, 0.02, z);                                            // leveler plate inside
    ys.box("yellow", 0.25, 1.1, 0.25, x + s * 2.6, L.yard + 0.55, z - 3.0); ys.box("yellow", 0.25, 1.1, 0.25, x + s * 2.6, L.yard + 0.55, z + 3.0);
  };
  L.inDoors.forEach(z => dockKit(-60, z, -1)); L.outDoors.forEach(z => dockKit(60, z, 1));
  // canopy over docks
  ys.box("steel", 4, 0.2, 44, -62, 6.4, 0); ys.box("steel", 4, 0.2, 48, 62, 6.4, 0);
  // high-bay lamps
  const lampM = [], housM = []; for (const x of frames) for (const z of [-21, -11, 0, 11, 21]) { lampM.push(mat(x + 4, L.eave - 0.62, z, 0, 0.5, 0.04, 0.5)); housM.push(mat(x + 4, L.eave - 0.45, z, 0, 0.62, 0.3, 0.62)); }
  root.add(instanced(CYL, MAT.lamp, lampM, false)); root.add(instanced(new T.CylinderGeometry(0.3, 0.5, 1, 16), MAT.darksteel, housM, false));
  // light pools on the floor under every high-bay lamp (fade in at night), dock signal housings
  const poolM = []; for (const x of frames) for (const z of [-21, -11, 0, 11, 21]) poolM.push(mat(x + 4, 0.03, z, 0, 15, 15, 1, -Math.PI / 2));
  for (const x of [-100, -76, 76, 100]) for (const z of [-36, -12, 12, 36]) poolM.push(mat(x, L.yard + 0.03, z, 0, 30, 30, 1, -Math.PI / 2));
  FC.pools = instanced(new T.PlaneGeometry(1, 1), MAT.pool, poolM, false); FC.pools.receiveShadow = false; FC.pools.renderOrder = 2; root.add(FC.pools);
  L.inDoors.forEach(z => ys.box("black", 0.22, 0.5, 0.3, -59.85, 4.9, z + 2.35)); L.outDoors.forEach(z => ys.box("black", 0.22, 0.5, 0.3, 59.85, 4.9, z + 2.35));
  // safety: fire points on the north-wall columns, rack-end protectors, bollards at the dock doors, walkway guard rail
  for (const x of frames) if ((x + 56) % 16 === 0) { ys.box("red", 0.16, 0.5, 0.16, x + 0.5, 1.25, -halfSpan + 0.75); ys.box("white", 0.5, 0.5, 0.03, x + 0.5, 2.1, -halfSpan + 0.42); }
  for (const zr of L.rackRows) for (const x of [L.rackX0 - 0.32, L.rackX1 + 0.32]) ys.box("yellow", 0.16, 0.42, 2.7, x, 0.21, zr);
  for (const z of L.inDoors) for (const dz of [-2.3, 2.3]) ys.add("yellow", CYL, mat(-57.6, 0.5, z + dz, 0, 0.22, 1.0, 0.22));
  for (const z of L.outDoors) for (const dz of [-2.9, 2.9]) ys.add("yellow", CYL, mat(47.4, 0.5, z + dz, 0, 0.22, 1.0, 0.22));
  for (const [a, b] of [[-34, 1.6], [5, 9.2], [11.8, 40]]) { for (const y of [0.55, 1.0]) ys.box("yellow", b - a, 0.06, 0.06, (a + b) / 2, y, 23.2); for (let x = a; x <= b + 0.01; x += (b - a) / Math.max(1, Math.round((b - a) / 2.4))) ys.box("yellow", 0.07, 1.0, 0.07, x, 0.5, 23.2); }
  // dock number signs
  L.inDoors.forEach((z, i) => { const s = new T.Mesh(new T.PlaneGeometry(2.4, 0.75), new T.MeshBasicMaterial({ map: signTexture("IN " + (i + 1)), toneMapped: false })); s.position.set(-60.2, 5.2, z); s.rotation.y = -Math.PI / 2; root.add(s); });
  L.outDoors.forEach((z, i) => { const s = new T.Mesh(new T.PlaneGeometry(2.4, 0.75), new T.MeshBasicMaterial({ map: signTexture(["10:00", "14:00", "18:00", "21:30"][i], null, "#0e4d3a"), toneMapped: false })); s.position.set(60.2, 5.2, z); s.rotation.y = Math.PI / 2; root.add(s); });

  /* office mezzanine with glass + stairs, staff entrance */
  await step(40, "Building the office and entrance…");
  ys.box("concrete", 12, 0.3, 9, -52, 3.35, 25); for (const [px, pz] of [[-57.6, 20.8], [-46.4, 20.8], [-57.6, 29.2], [-46.4, 29.2]]) ys.box("darksteel", 0.3, 3.3, 0.3, px, 1.65, pz);
  ys.box("glass", 12, 2.8, 0.06, -52, 4.9, 20.5); ys.box("glass", 0.06, 2.8, 9, -46, 4.9, 25);
  ys.box("white", 12, 0.25, 9, -52, 6.4, 25);
  for (let i = 0; i < 4; i++) { ys.box("desk", 1.6, 0.06, 0.8, -55.5 + i * 2.6, 4.25, 23); ys.box("screen", 0.6, 0.38, 0.04, -55.5 + i * 2.6, 4.55, 22.75); }
  for (let i = 0; i < 12; i++) ys.box("steel", 1.2, 0.18, 0.3, -45.6 + i * 0.0, 0.15 + i * 0.28, 29.0 - i * 0.3);
  ys.box("yellow", 0.06, 1.0, 4, -45.0, 4.0, 27.2);
  ys.box("glass", 3, 2.6, 0.08, -30, 1.3, 30.05); ys.box("darksteel", 3.3, 0.2, 0.3, -30, 2.7, 30);
  // perimeter fence + gate house + lamp posts + a few trees (site context)
  const fenceM = []; for (let x = -118; x <= 118; x += 3) { fenceM.push(mat(x, L.yard + 1, -50, 0, 0.08, 2, 0.08)); }
  for (let z = -50; z <= 41; z += 3) { fenceM.push(mat(-118, L.yard + 1, z, 0, 0.08, 2, 0.08)); fenceM.push(mat(118, L.yard + 1, z, 0, 0.08, 2, 0.08)); }
  root.add(instanced(BOX, MAT.steel, fenceM, false));
  ys.box("glass", 236, 1.9, 0.02, 0, L.yard + 1, -50); ys.box("glass", 0.02, 1.9, 91, -118, L.yard + 0.95, -4.5); ys.box("glass", 0.02, 1.9, 91, 118, L.yard + 0.95, -4.5);
  ys.box("white", 4, 3, 3.5, -112, L.yard + 1.5, 55); ys.box("glass", 4.05, 1.2, 3.55, -112, L.yard + 2.2, 55); ys.box("darksteel", 4.6, 0.25, 4.1, -112, L.yard + 3.1, 55);
  const postM = [], headM = []; for (const x of [-100, -76, 76, 100]) for (const z of [-36, -12, 12, 36]) { postM.push(mat(x, L.yard + 4.5, z, 0, 0.18, 9, 0.18)); headM.push(mat(x, L.yard + 9, z, 0, 0.9, 0.15, 0.4)); }
  root.add(instanced(CYL, MAT.darksteel, postM)); FC.yardLamps = instanced(BOX, MAT.lamp.clone(), headM, false); root.add(FC.yardLamps);
  const tr = rng(3), treeM = [], trunkM = []; for (let i = 0; i < 38; i++) { const side = i % 2 ? 1 : -1; const x = (tr() * 220 - 110); const z = 60 + tr() * 30; const s = 3 + tr() * 3;
    treeM.push(mat(x, L.yard + s * 0.9 + 1.5, z, 0, s, s * 1.4, s)); trunkM.push(mat(x, L.yard + 1, z, 0, 0.5, 2, 0.5)); }
  root.add(instanced(new T.ConeGeometry(0.5, 1, 8), MAT.tree, treeM)); root.add(instanced(CYL, MAT.trunk, trunkM));

  /* storage racking (instanced) */
  await step(52, "Assembling pallet racking…");
  const upM = [], beamM = [], slots = [];
  for (const zc of L.rackRows) {
    for (let b = 0; b <= L.bays; b++) { const x = L.rackX0 + b * L.bayW; for (const dz of [-1.2, -0.1, 0.1, 1.2]) upM.push(mat(x, 3.1, zc + dz, 0, 0.1, 6.2, 0.1)); }
    for (let b = 0; b < L.bays; b++) { const x = L.rackX0 + (b + 0.5) * L.bayW;
      for (const y of L.beamY) for (const dz of [-1.2, -0.1, 0.1, 1.2]) beamM.push(mat(x, y, zc + dz, 0, L.bayW - 0.1, 0.12, 0.06));
      for (let li = 0; li < L.levels.length; li++) for (const side of [-1, 1]) for (const px of [-0.75, 0.75]) slots.push({ x: x + px, y: L.levels[li], z: zc + side * 0.65, row: zc, bay: b, lvl: li }); }
    // frame bracing (diagonals) at row ends
  }
  root.add(instanced(BOX, MAT.upright, upM)); root.add(instanced(BOX, MAT.beam, beamM));
  // existing stock (illustrative, fixed) and stock stowed this week (data: 1 pallet = 10 cartons)
  const sr = rng(11); const old = [], fresh = [];
  for (const s of slots) (sr() < 0.30 ? old : fresh).push(s);
  fresh.sort((a, b) => (a.bay - b.bay) || (a.lvl - b.lvl) || (a.row - b.row) || (a.x - b.x));   // put away from the inbound side first
  const palletGeo = new T.BoxGeometry(1.2, 0.14, 1.0), loadGeo = new T.BoxGeometry(1.08, 1.0, 0.95);
  const pm = s => mat(s.x, s.y + 0.07, s.z), lm = s => mat(s.x, s.y + 0.64, s.z);
  root.add(instanced(palletGeo, MAT.pallet, old.map(pm)));
  const oldLoad = instanced(loadGeo, MAT.boxOld, old.map(s => { const hh = 0.55 + sr() * 0.5; return mat(s.x, s.y + 0.14 + hh / 2, s.z, 0, 0.9 + sr() * 0.1, hh, 0.92 + sr() * 0.08); }));
  const tint = new T.Color(); old.forEach((s, i) => oldLoad.setColorAt(i, tint.setHSL(0.07 + sr() * 0.05, 0.12 + sr() * 0.25, 0.62 + sr() * 0.25))); root.add(oldLoad);
  FC.slots = { fresh, old }; FC.geo = { pallet: palletGeo, load: loadGeo };
  FC.capacity = { old: old.length, fresh: fresh.length };

  /* conveyors: induction, pack line, take-away, sorter loop, chutes */
  await step(62, "Installing conveyors and pack stations…");
  const conv = new Batch(); FC.belts = [];
  const belt = (x0, z0, x1, z1, y = 0.85, w = 0.8) => {
    const len = Math.hypot(x1 - x0, z1 - z0), ang = Math.atan2(x1 - x0, z1 - z0), cx = (x0 + x1) / 2, cz = (z0 + z1) / 2;
    const bt = new T.Mesh(new T.BoxGeometry(w, 0.06, len), MAT.belt.clone()); bt.material.map = MAT.belt.map.clone(); bt.material.map.repeat.set(1, len / 2); bt.material.map.needsUpdate = true;
    bt.position.set(cx, y, cz); bt.rotation.y = ang; bt.receiveShadow = true; root.add(bt); FC.belts.push(bt.material.map);
    for (const s of [-1, 1]) conv.add("steel", BOX, mat(cx + Math.cos(ang) * s * (w / 2 + 0.05), y + 0.05, cz - Math.sin(ang) * s * (w / 2 + 0.05), ang, 0.08, 0.22, len));
    for (let k = 0; k <= len; k += 2.5) { const px = x0 + (x1 - x0) * k / len, pz = z0 + (z1 - z0) * k / len; conv.box("darksteel", w * 0.9, y - 0.03, 0.08, px, (y - 0.03) / 2, pz, ang); }
  };
  belt(L.indX, -28, L.indX, L.mainZ); belt(L.indX, L.mainZ, 32.5, L.mainZ);
  belt(12, L.takeZ, L.sorter.x0, L.takeZ);
  const S = L.sorter; belt(S.x0, S.z1, S.x0, S.z0, 1.0, 1.0); belt(S.x0, S.z0, S.x1, S.z0, 1.0, 1.0); belt(S.x1, S.z0, S.x1, S.z1, 1.0, 1.0); belt(S.x1, S.z1, S.x0, S.z1, 1.0, 1.0);
  for (const z of L.outDoors) { conv.add("steel", BOX, mat((S.x1 + L.laneX0) / 2 + 0.3, 0.75, z, 0, L.laneX0 - S.x1 + 0.6, 0.06, 1.0, 0, -0.18)); }
  // pick-to-belt chutes at each aisle end
  for (const z of L.aisles) conv.box("yellow", 1.2, 0.06, 0.9, L.indX - 0.9, 0.95, z);
  // pack stations: bench, monitor, printer, carton stack
  for (const x of L.benchX) {
    conv.box("desk", 1.6, 0.06, 0.9, x, 0.92, L.benchZ); for (const dx of [-0.74, 0.74]) conv.box("darksteel", 0.06, 0.9, 0.8, x + dx, 0.45, L.benchZ);
    conv.box("black", 0.5, 0.33, 0.04, x - 0.42, 1.33, L.benchZ + 0.3); conv.box("darksteel", 0.06, 0.25, 0.06, x - 0.42, 1.08, L.benchZ + 0.3);
    conv.box("white", 0.28, 0.2, 0.33, x + 0.52, 1.05, L.benchZ + 0.22); conv.box("box", 0.5, 0.5, 0.06, x + 0.62, 0.5, L.benchZ - 0.4);
  }
  // sort induct station + receiving desks + battery chargers
  conv.box("desk", 0.7, 0.06, 6.0, S.x0 - 0.62, 0.92, 10.8); for (const z of [8.2, 13.4]) conv.box("darksteel", 0.5, 0.9, 0.06, S.x0 - 0.62, 0.45, z);
  // accumulation table for totes waiting to be packed, and the crossover bridge over the main belt
  conv.box("steel", 19.4, 0.06, 1.1, 21.6, 0.9, 20.55); for (let x = 12.4; x <= 31; x += 3.1) conv.box("darksteel", 0.08, 0.88, 0.9, x, 0.44, 20.55);
  conv.box("steel", 1.4, 0.08, 1.3, L.bridgeX, 1.08, L.mainZ);
  for (const s of [-1, 1]) { for (let i = 0; i < 4; i++) conv.box("steel", 1.4, 0.06, 0.3, L.bridgeX, 0.24 + i * 0.26, L.mainZ + s * (1.55 - i * 0.3));
    for (const dx of [-0.7, 0.7]) { conv.box("yellow", 0.05, 1.0, 0.05, L.bridgeX + dx, 1.6, L.mainZ + s * 0.6); conv.box("yellow", 0.05, 1.0, 0.05, L.bridgeX + dx, 0.75, L.mainZ + s * 1.6); } }
  for (const dx of [-0.7, 0.7]) conv.box("yellow", 0.05, 0.05, 1.25, L.bridgeX + dx, 2.1, L.mainZ);
  for (const z of L.inDoors) { conv.box("desk", 1.5, 0.06, 0.8, -44.5, 0.92, z + 3.2); conv.box("black", 0.5, 0.33, 0.04, -44.5, 1.3, z + 3.5); }
  for (let i = 0; i < 4; i++) conv.box("darksteel", 0.6, 1.4, 0.4, -43 + i * 1.6, 0.7, 29.3);
  // big LED wall screen on north wall (live KPIs drawn by app)
  const ledC = document.createElement("canvas"); ledC.width = 1024; ledC.height = 320;
  const ledT = new T.CanvasTexture(ledC); ledT.colorSpace = T.SRGBColorSpace;
  const led = new T.Mesh(new T.PlaneGeometry(16, 5), new T.MeshBasicMaterial({ map: ledT, toneMapped: false })); led.position.set(-12, 8.4, -29.8); root.add(led);
  conv.box("black", 16.6, 5.6, 0.2, -12, 8.4, -29.95);
  FC.led = { canvas: ledC, tex: ledT, mesh: led };
  // zone hanging signs
  const sign = (txt, x, z) => { const m = new T.Mesh(new T.PlaneGeometry(4.2, 1.3), new T.MeshBasicMaterial({ map: signTexture(txt), toneMapped: false, side: T.DoubleSide })); m.position.set(x, 9.0, z); root.add(m);
    conv.box("darksteel", 0.03, L.eave - 9.65, 0.03, x - 1.6, 9.65 + (L.eave - 9.65) / 2, z); conv.box("darksteel", 0.03, L.eave - 9.65, 0.03, x + 1.6, 9.65 + (L.eave - 9.65) / 2, z); return m; };
  // sorter jam beacons: red warning lights on the four corners of the sorter loop, lit only while it is jammed
  { const bm = new T.MeshBasicMaterial({ color: 0xff2d1f, toneMapped: false, transparent: true, opacity: 1 }), Sx = L.sorter, g = new T.Group();
    for (const [x, z] of [[Sx.x0, Sx.z0], [Sx.x1, Sx.z0], [Sx.x0, Sx.z1], [Sx.x1, Sx.z1]]) { const m = new T.Mesh(new T.SphereGeometry(0.42, 12, 10), bm); m.position.set(x, 3.1, z); g.add(m);
      const pole = new T.Mesh(new T.CylinderGeometry(0.06, 0.06, 2.0, 6), MAT.darksteel); pole.position.set(x, 2.0, z); g.add(pole); }
    g.visible = false; root.add(g); FC.jamBeacon = { g, m: bm }; }
  FC.signs = [sign("RECEIVING", -51, 0), sign("STORAGE", -16, 19), sign("PICK", 6, -4), sign("PACKING", 21, 15), sign("SORTATION", 40, -3), sign("SHIPPING", 54, 0)];

  ys.build(MAT, root); rafter.build(MAT, root); conv.build(MAT, root);

  /* car park and spare trailers (site context, illustrative) */
  await step(74, "Parking trucks and forklifts…");
  { const ck = [], gk = [], cr = rng(21), M = FC.models; const cols = [0xd8dadc, 0x23262b, 0x8a1f24, 0x1f4f8a, 0xb9bdc3, 0x4a4d52, 0xe8e6df];
    const body = M.merge([[BOX, mat(0, 0.48, 0, 0, 4.2, 0.62, 1.78), 0xffffff], [BOX, mat(-0.2, 1.02, 0, 0, 2.3, 0.5, 1.6), 0xffffff]]);
    const glassG = M.merge([[BOX, mat(-0.2, 1.03, 0, 0, 2.34, 0.4, 1.62), 0], [BOX, mat(1.5, 0.2, 0.7, 0, 0.62, 0.62, 0.22), 0], [BOX, mat(-1.4, 0.2, 0.7, 0, 0.62, 0.62, 0.22), 0], [BOX, mat(1.5, 0.2, -0.7, 0, 0.62, 0.62, 0.22), 0], [BOX, mat(-1.4, 0.2, -0.7, 0, 0.62, 0.62, 0.22), 0]]);
    for (let i = 0; i < 25; i++) if (cr() < 0.72) { ck.push([mat(-55.7 + i * 4.6, L.yard, 36.9 + cr() * 0.5, Math.PI / 2 + (cr() < 0.5 ? Math.PI : 0)), cols[(cr() * cols.length) | 0]]); }
    body.deleteAttribute("color"); glassG.deleteAttribute("color");
    const cars = instanced(body, MAT.car, ck.map(c => c[0])); const cc = new T.Color(); ck.forEach((c, i) => cars.setColorAt(i, cc.set(c[1]))); root.add(cars);
    root.add(instanced(glassG, MAT.glassDark, ck.map(c => c[0]), false));
    for (const [x, z] of [[-104, -34], [-104, -28]]) { const sp = M.truck("SPARE TRAILER", "#7a7f87", 0x5d636b); sp.position.set(x, L.yard, z); M.setTruckDoors(sp, 0); root.add(sp); } }
  await step(84, "Calling the shift in…");
  FC.crews = [new FC.Crew(0)];

  /* pickable zones */
  FC.zones = [];
  const zone = (id, x0, z0, x1, z1) => { const m = new T.Mesh(new T.BoxGeometry(x1 - x0, 7, z1 - z0), new T.MeshBasicMaterial({ transparent: true, opacity: 0, depthWrite: false }));
    m.position.set((x0 + x1) / 2, 3.5, (z0 + z1) / 2); m.userData = { kind: "zone", id }; root.add(m);
    const glow = new T.Mesh(new T.PlaneGeometry(x1 - x0, z1 - z0), new T.MeshBasicMaterial({ color: 0x3987e5, transparent: true, opacity: 0, depthWrite: false }));
    glow.rotation.x = -Math.PI / 2; glow.position.set((x0 + x1) / 2, 0.03, (z0 + z1) / 2); root.add(glow); m.userData.glow = glow;
    // heat-map overlay: one tinted floor plane per zone; colour and opacity ease towards their targets (gradual transitions)
    const ov = new T.Mesh(new T.PlaneGeometry(x1 - x0, z1 - z0), new T.MeshBasicMaterial({ color: 0x0ca30c, transparent: true, opacity: 0, depthWrite: false, toneMapped: false }));
    ov.rotation.x = -Math.PI / 2; ov.position.set((x0 + x1) / 2, 0.045, (z0 + z1) / 2); ov.visible = false; ov.renderOrder = 2; root.add(ov);
    m.userData.ov = ov; m.userData.ovCol = new T.Color(0x0ca30c); m.userData.ovOn = 0;
    FC.zones.push(m); return m; };
  zone("receive", -59.5, -16, -42, 16); zone("stow", -42, -29, -35.5, 22); zone("storage", L.rackX0 - 0.5, -29, L.rackX1 + 0.5, 16);
  zone("pick", 3, -29.5, 12, 14); zone("pack", 11, 14, 33, 21); zone("sort", S.x0 - 1.5, S.z0 - 1.5, S.x1 + 1.5, S.z1 + 1.5); zone("ship", L.laneX0, -22, 59.5, 22);
  FC.zoneCenter = id => { const z = FC.zones.find(m => m.userData.id === id); return z ? z.position.clone().setY(0) : new T.Vector3(); };

  initCamera(canvas);
  await step(96, "Turning on the lights…");
  FC.setTheme("dark");
  return FC;
};

const v3 = (x, z) => new T.Vector3(x, 0, z);

/* ------------------------------------------------------------------ camera with damping, fly-to and follow */
let CAM;
function initCamera(canvas) {
  CAM = { tgt: new T.Vector3(0, 0, 0), cur: new T.Vector3(0, 0, 0), r: 140, rc: 160, th: 0.6, thc: 0.9, ph: 0.92, phc: 0.7, follow: null, lam: 4.5, tour: false, tourT: 0, tourI: 0 };
  FC.CAM = CAM;
  const ptr = new Map(); let drag = null, pinch = 0;
  canvas.addEventListener("pointerdown", e => { canvas.setPointerCapture(e.pointerId); ptr.set(e.pointerId, { x: e.clientX, y: e.clientY }); drag = { x: e.clientX, y: e.clientY, pan: e.button === 2 || e.shiftKey, moved: 0 };
    if (ptr.size === 2) { const [a, b] = [...ptr.values()]; pinch = Math.hypot(a.x - b.x, a.y - b.y); } FC.stopAuto(); });
  canvas.addEventListener("pointermove", e => {
    if (ptr.has(e.pointerId)) ptr.set(e.pointerId, { x: e.clientX, y: e.clientY });
    if (ptr.size === 2) { const [a, b] = [...ptr.values()]; const d = Math.hypot(a.x - b.x, a.y - b.y); if (pinch) CAM.r = clamp(CAM.r * pinch / d, 8, 320); pinch = d; if (drag) drag.moved += 10; return; }
    if (!drag) { FC.onHover && FC.onHover(e); return; }
    const dx = e.clientX - drag.x, dy = e.clientY - drag.y; drag.moved += Math.abs(dx) + Math.abs(dy);
    if (drag.pan) { const k = CAM.r / 900; const right = new T.Vector3(Math.cos(CAM.th), 0, -Math.sin(CAM.th)), fwd = new T.Vector3(Math.sin(CAM.th), 0, Math.cos(CAM.th));
      CAM.tgt.addScaledVector(right, -dx * k).addScaledVector(fwd, -dy * k); CAM.follow = null; }
    else { CAM.th -= dx * 0.005; CAM.ph = clamp(CAM.ph - dy * 0.004, 0.06, 1.48); }
    drag.x = e.clientX; drag.y = e.clientY; });
  const up = e => { ptr.delete(e.pointerId); if (ptr.size < 2) pinch = 0; if (drag && drag.moved < 6 && e.type === "pointerup") FC.onClick && FC.onClick(e); if (!ptr.size) drag = null; };
  canvas.addEventListener("pointerup", up); canvas.addEventListener("pointercancel", up);
  canvas.addEventListener("contextmenu", e => e.preventDefault());
  canvas.addEventListener("wheel", e => { e.preventDefault(); CAM.r = clamp(CAM.r * Math.exp(e.deltaY * 0.0012), 8, 320); FC.stopAuto(); }, { passive: false });
  canvas.addEventListener("pointerleave", () => FC.onHover && FC.onHover(null));
}
FC.VIEWS = {
  overview: { t: [4, -2, 2], r: 132, th: 0.55, ph: 1.08, label: "Overview" },
  inbound: { t: [-62, 0, 0], r: 46, th: -0.95, ph: 1.08, label: "Inbound docks" },
  storage: { t: [-16, 2, -3], r: 34, th: 0.42, ph: 1.12, label: "Storage racks" },
  pick: { t: [12, 1, 4], r: 34, th: 0.95, ph: 1.0, label: "Pick & pack" },
  outbound: { t: [50, 0, 0], r: 44, th: -0.75, ph: 0.98, label: "Sort & shipping" },
  top: { t: [0, 0, 4], r: 150, th: 0.0001, ph: 0.06, label: "Floor plan" },
};
FC.view = (name, snap) => { const v = FC.VIEWS[name]; if (!v) return; CAM.follow = null; CAM.tgt.set(...v.t); CAM.r = v.r; CAM.th = v.th; CAM.ph = v.ph;
  const asp = FC.cam.aspect || 1.6; if (asp < 1.3) CAM.r *= Math.min(1.9, 1.25 / asp);
  if (snap) { CAM.cur.copy(CAM.tgt); CAM.rc = CAM.r; CAM.thc = CAM.th; CAM.phc = CAM.ph; } };
FC.setCam = (x, y, z, r, th, ph) => { CAM.follow = null; CAM.tgt.set(x, y, z); CAM.cur.copy(CAM.tgt); CAM.r = CAM.rc = r; CAM.th = CAM.thc = th; CAM.ph = CAM.phc = ph; };
FC.followObj = obj => { CAM.follow = obj; CAM.r = 22; CAM.ph = 0.95; };
FC.stopAuto = () => { if (CAM.tour) { CAM.tour = false; FC.onTourEnd && FC.onTourEnd(); } };
FC.startTour = () => { CAM.tour = true; CAM.tourT = 0; CAM.tourI = 0; FC.view("overview"); };
const TOUR = ["overview", "inbound", "storage", "pick", "outbound"];
function updateCamera(dt, motion) {
  if (CAM.tour) { CAM.tourT += dt; CAM.th += dt * 0.05; if (CAM.tourT > 8) { CAM.tourT = 0; CAM.tourI = (CAM.tourI + 1) % TOUR.length; FC.view(TOUR[CAM.tourI]); CAM.tour = true; } }
  if (CAM.follow) { const p = CAM.follow.g ? CAM.follow.g.position : CAM.follow.position; CAM.tgt.set(p.x, 1, p.z); }
  const lam = motion ? (CAM.tour ? 1.2 : CAM.lam) : 60;
  CAM.cur.x = damp(CAM.cur.x, CAM.tgt.x, lam, dt); CAM.cur.y = damp(CAM.cur.y, CAM.tgt.y, lam, dt); CAM.cur.z = damp(CAM.cur.z, CAM.tgt.z, lam, dt);
  CAM.rc = damp(CAM.rc, CAM.r, lam, dt); CAM.phc = damp(CAM.phc, CAM.ph, lam, dt);
  let dth = CAM.th - CAM.thc; dth = Math.atan2(Math.sin(dth), Math.cos(dth)); CAM.thc += dth * (1 - Math.exp(-lam * dt));
  const c = FC.cam; c.position.set(CAM.cur.x + CAM.rc * Math.sin(CAM.phc) * Math.sin(CAM.thc), CAM.cur.y + CAM.rc * Math.cos(CAM.phc), CAM.cur.z + CAM.rc * Math.sin(CAM.phc) * Math.cos(CAM.thc));
  if (c.position.y < L.yard + 1.2) c.position.y = L.yard + 1.2;
  c.lookAt(CAM.cur);
}

/* ------------------------------------------------------------------ theme / quality / sky */
FC.setTheme = mode => { FC.theme = mode; };
FC.setQuality = q => { FC.quality = q; FC.R.shadowMap.enabled = q === "high"; FC.scene.environment = q === "high" ? FC.env || null : null; FC.R.setPixelRatio(q === "high" ? Math.min(window.devicePixelRatio || 1, 2) : 1);
  FC.scene.traverse(o => { if (o.material && o.material.needsUpdate !== undefined) o.material.needsUpdate = true; }); FC.resize(); };
FC.insets = { l: 0, r: 0 };
FC.setInsets = (l, r) => { FC.insets.l = l; FC.insets.r = r; FC.resize(); };
FC.split = false;
FC.setSplit = on => { FC.split = !!on; if (on && FC.crews.length < 2) FC.crews.push(new FC.Crew(1)); FC.resize(); };
FC.resize = () => { const c = FC.R.domElement; const w = c.clientWidth, h = c.clientHeight; FC.R.setSize(w, h, false);
  FC.cam.fov = w < 700 ? 58 : 42;
  if (FC.split) { FC.cam.clearViewOffset(); FC.cam.aspect = (w / 2) / h; FC.cam.updateProjectionMatrix(); return; }
  const d = (FC.insets.l - FC.insets.r) / 2, free = Math.max(200, w - FC.insets.l - FC.insets.r);
  FC.cam.aspect = free / h;
  // shift the centre of the 3D view into the free space between the side panels
  if (Math.abs(d) > 1) { const fw = w + 2 * Math.abs(d); FC.cam.aspect = fw / h; FC.cam.setViewOffset(fw, h, d > 0 ? 0 : 2 * Math.abs(d), 0, w, h); FC.cam.aspect = fw / h; }
  else FC.cam.clearViewOffset();
  FC.cam.updateProjectionMatrix(); };
const SKY = { nightTop: new T.Color(0x050b16), nightHor: new T.Color(0x142238), dayTop: new T.Color(0x2f72c8), dayHor: new T.Color(0xc5def2), warm: new T.Color(0xf2a06a) };
const cTop = new T.Color(), cHor = new T.Color(); let envK = -1;
function updateSky(minOfDay) {
  // Dubai, mid-November: sunrise about 06:25, sunset about 17:30
  const h = minOfDay / 60, rise = 6.4, set = 17.5;
  const dayK = clamp((h - rise + 0.6) / 1.2, 0, 1) * clamp((set + 0.6 - h) / 1.2, 0, 1);
  const k = clamp((h - rise) / (set - rise), 0, 1), elev = Math.sin(k * Math.PI), az = lerp(-1.25, 1.25, k);
  const edge = clamp(Math.max(0, 1 - Math.abs(h - rise) / 0.9) + Math.max(0, 1 - Math.abs(h - set) / 0.9), 0, 1);
  cTop.copy(SKY.nightTop).lerp(SKY.dayTop, dayK); cHor.copy(SKY.nightHor).lerp(SKY.dayHor, dayK).lerp(SKY.warm, edge * 0.6);
  const { hemi, sun, fill } = FC.lights, u = FC.sky.u;
  sun.position.set(Math.sin(az) * 150, 30 + elev * 170, -Math.cos(az) * 90 + 60); sun.target.position.set(0, 0, 0);
  u.top.value.copy(cTop); u.horizon.value.copy(cHor); u.sunDir.value.copy(sun.position).normalize(); u.night.value = 1 - dayK;
  u.sunCol.value.setHSL(0.09, 0.9, 0.5 + 0.3 * elev).multiplyScalar(dayK);
  FC.sky.dome.position.copy(FC.cam.position); FC.scene.fog.color.copy(cHor); FC.R.setClearColor(cHor);
  sun.intensity = 0.1 + 2.6 * dayK * (0.3 + 0.7 * elev); hemi.intensity = 0.34 + 0.5 * dayK; fill.intensity = 0.2 + 0.06 * (1 - dayK);
  hemi.color.copy(cHor).lerp(SKY.dayHor, 0.5); sun.color.setHSL(0.09, 0.55 + 0.4 * (1 - elev), 0.82 + 0.14 * elev);
  const night = 1 - dayK;
  FC.yardLamps.material.emissiveIntensity = 0.1 + 3.2 * night; FC.MAT.lamp.emissiveIntensity = 1.4 + 1.6 * night;
  FC.MAT.pool.opacity = 0.08 + 0.92 * night; FC.MAT.vehLights.color.setScalar(0.55 + 1.2 * night); FC.MAT.screen.emissiveIntensity = 0.5 + 0.6 * night;
  const ek = Math.round((0.28 + 0.72 * dayK) * 40) / 40; if (ek !== envK) { envK = ek; for (const [m, b] of FC.envBase) m.envMapIntensity = b * ek; }
  FC.R.toneMappingExposure = 0.98 + 0.12 * dayK;
  return dayK;
}

/* ------------------------------------------------------------------ per-frame update: sky, belts, crews, camera, LED wall */
FC.update = function (S, dt) {
  FC.dayK = updateSky(((S.t % 1440) + 1440) % 1440);
  const beltV = S.playing && S.motion ? Math.min(3.2, S.speed * 60) : 0;   // belts run at 1 m/s; capped on screen at fast playback
  for (const m of FC.belts) m.offset.y -= dt * beltV * 0.5;
  for (let i = 0; i < FC.crews.length; i++) { const c = FC.crews[i], on = i < S.runs.length; c.g.visible = on; if (!on) continue; if (c.run !== S.runs[i]) c.bind(S.runs[i]); c.pose(S, dt); }
  if (FC.jamBeacon) { const jam = !!(S.a && S.a.jam); FC.jamBeacon.g.visible = jam; if (jam) FC.jamBeacon.m.opacity = 0.45 + 0.55 * Math.abs(Math.sin(performance.now() / 260)); }
  updateCamera(dt, S.motion);
  const nowMs = performance.now();   // redraw the LED wall at most 4 times a second
  if (FC.led.dirty !== S.led.key && (!FC.led.at || nowMs - FC.led.at > 250 || S.snap)) { FC.led.dirty = S.led.key; FC.led.at = nowMs; drawLED(S.led); }
};
function drawLED(d) {
  const g = FC.led.canvas.getContext("2d"), W = 1024, H = 320;
  g.fillStyle = "#04080d"; g.fillRect(0, 0, W, H);
  g.fillStyle = "rgba(57,135,229,0.10)"; for (let y = 0; y < H; y += 4) g.fillRect(0, y, W, 1);
  g.font = "700 30px system-ui"; g.fillStyle = "#6da7ec"; g.textAlign = "left"; g.fillText("SMART FC · CONTROL TOWER", 30, 48);
  g.textAlign = "right"; g.fillStyle = "#f0efec"; g.fillText(d.clock, W - 30, 48); g.textAlign = "left";
  const cell = (x, lab, val, col) => { g.font = "600 22px system-ui"; g.fillStyle = "#9aa4b2"; g.fillText(lab, x, 110); g.font = "800 64px system-ui"; g.fillStyle = col; g.fillText(val, x, 180); };
  const n = v => Math.round(v).toLocaleString("en-US");
  cell(30, "OPEN ORDERS", n(d.open), d.open > 1000 ? "#ff6b6b" : d.open > 600 ? "#fab219" : "#7ed5b0");
  cell(300, "WAITING TO PICK", n(d.pick), d.pick > 1000 ? "#ff6b6b" : "#f0efec");
  cell(590, "STAGED", n(d.staged), "#f0efec"); cell(800, "LATE NOW", n(d.late), d.late > 0 ? "#ff6b6b" : "#7ed5b0");
  g.font = "600 24px system-ui"; g.fillStyle = "#c3c2b7"; g.fillText(d.line || "", 30, 262);
  g.fillStyle = "#3987e5"; g.fillRect(30, 286, (W - 60) * clamp(d.dayFrac, 0, 1), 6);
  FC.led.tex.needsUpdate = true;
}

/* ------------------------------------------------------------------ rendering (single view or two runs side by side), picking, labels */
FC.render = () => {
  const R = FC.R, c = R.domElement, w = c.clientWidth, h = c.clientHeight, two = FC.split && FC.crews.length > 1 && FC.crews[1].run;
  if (!two) { FC.crews.forEach((cr, i) => { cr.g.visible = i === 0; }); R.setScissorTest(false); R.setViewport(0, 0, w, h); R.render(FC.scene, FC.cam); return; }
  R.setScissorTest(true); const hw = Math.floor(w / 2);
  for (let i = 0; i < 2; i++) { FC.crews[0].g.visible = i === 0; FC.crews[1].g.visible = i === 1; R.setViewport(i * hw, 0, hw, h); R.setScissor(i * hw, 0, hw, h); R.render(FC.scene, FC.cam); }
  R.setScissorTest(false);
};
const ray = new T.Raycaster(), ndc = new T.Vector2(), tmpV = new T.Vector3();
FC.pick = (cx, cy) => {
  const r = FC.R.domElement.getBoundingClientRect(), two = FC.split && FC.crews.length > 1 && FC.crews[1].run; let x = (cx - r.left) / r.width, half = 0;
  if (two) { half = x >= 0.5 ? 1 : 0; x = x * 2 - half; }
  ndc.set(x * 2 - 1, -((cy - r.top) / r.height) * 2 + 1); ray.setFromCamera(ndc, FC.cam);
  const crew = FC.crews[half], objs = crew.pickables(); objs.push(FC.led.mesh);
  FC.crews.forEach((c, i) => { c.g.visible = i === half; });
  const hits = ray.intersectObjects(objs, true).concat(ray.intersectObjects(FC.zones, false));
  for (const h of hits) {
    let o = h.object; while (o && !o.userData.pickRoot && !o.userData.kind && o !== FC.led.mesh) o = o.parent;
    if (!o) continue;
    if (o === FC.led.mesh) return { kind: "led", half };
    if (o.userData.pickRoot) return { kind: o.userData.pickRoot.kind, ref: o.userData.pickRoot, half };
    if (o.userData.kind === "zone") return { kind: "zone", id: o.userData.id, ref: o, half };
  }
  return null;
};
FC.highlight = id => { for (const z of FC.zones) z.userData.glowTarget = z.userData.id === id ? 0.22 : 0; };
FC.tickGlow = dt => { for (const z of FC.zones) { const g = z.userData.glow; g.material.opacity = damp(g.material.opacity, z.userData.glowTarget || 0, 8, dt); g.visible = g.material.opacity > 0.005;
  const u = z.userData, ov = u.ov; if (!ov) continue;
  const k = 1 - Math.exp(-4 * dt); ov.material.color.lerp(u.ovCol, k); ov.material.opacity = damp(ov.material.opacity, u.ovOn ? 0.42 : 0, 6, dt); ov.visible = ov.material.opacity > 0.005; } };
/* colours: { zoneId: "#rrggbb" } or null to switch the overlay off */
FC.setOverlay = colours => { for (const z of FC.zones) { const c = colours && colours[z.userData.id]; z.userData.ovOn = c ? 1 : 0; if (c) z.userData.ovCol.set(c); } };
FC.project = (x, y, z, half) => { tmpV.set(x, y, z).project(FC.cam); const c = FC.R.domElement, two = FC.split && FC.crews.length > 1 && FC.crews[1].run, w = two ? c.clientWidth / 2 : c.clientWidth;
  return { x: (tmpV.x + 1) / 2 * w + (two ? (half || 0) * w : 0), y: (1 - tmpV.y) / 2 * c.clientHeight, behind: tmpV.z > 1 }; };
FC.dispose = () => { FC.scene.traverse(o => { if (o.geometry) o.geometry.dispose(); if (o.material) { (Array.isArray(o.material) ? o.material : [o.material]).forEach(m => { if (m.map) m.map.dispose(); m.dispose(); }); } }); if (FC.env) FC.env.dispose(); FC.R.dispose(); };
})();
