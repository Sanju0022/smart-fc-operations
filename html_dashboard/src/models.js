/* Smart FC — detailed models: articulated people, tractor-trailers, counterbalance forklifts, pick carts, roll cages.
   Static parts of each model are merged into one vertex-coloured mesh to keep draw calls low. Units: metres. */
(function () {
"use strict";
const T = window.THREE, FC = window.FCScene, H = FC.h, TAU = Math.PI * 2;
const M = {}; FC.models = M;
const { BOX, CYL, SPH, mat, damp } = H;

M.merge = function (parts) {   // parts: [geometry, matrix, colour]
  let n = 0; const gs = [];
  for (const [g0, m, c] of parts) { const g = g0.index ? g0.toNonIndexed() : g0.clone(); g.applyMatrix4(m); n += g.attributes.position.count; gs.push([g, new T.Color(c)]); }
  const pos = new Float32Array(n * 3), nor = new Float32Array(n * 3), col = new Float32Array(n * 3); let o = 0;
  for (const [g, c] of gs) { const k = g.attributes.position.count; pos.set(g.attributes.position.array, o * 3); nor.set(g.attributes.normal.array, o * 3);
    for (let i = 0; i < k; i++) { col[(o + i) * 3] = c.r; col[(o + i) * 3 + 1] = c.g; col[(o + i) * 3 + 2] = c.b; } o += k; g.dispose(); }
  const geo = new T.BufferGeometry(); geo.setAttribute("position", new T.BufferAttribute(pos, 3)); geo.setAttribute("normal", new T.BufferAttribute(nor, 3)); geo.setAttribute("color", new T.BufferAttribute(col, 3));
  return geo;
};
function kit() {   // small parts-list builder
  const P = [];
  return { P,
    box: (c, w, h, d, x, y, z, rz = 0, ry = 0) => P.push([BOX, mat(x, y, z, ry, w, h, d, 0, rz), c]),
    cylZ: (c, r, len, x, y, z) => P.push([CYL, mat(x, y, z, 0, 2 * r, len, 2 * r, Math.PI / 2, 0), c]),
    cylX: (c, r, len, x, y, z) => P.push([CYL, mat(x, y, z, 0, 2 * r, len, 2 * r, 0, Math.PI / 2), c]),
    cylY: (c, r, len, x, y, z) => P.push([CYL, mat(x, y, z, 0, 2 * r, len, 2 * r), c]),
    sph: (c, r, x, y, z, sy = 1) => P.push([SPH, mat(x, y, z, 0, 2 * r, 2 * r * sy, 2 * r), c]) };
}
const mesh = (geo, material, cast = true) => { const m = new T.Mesh(geo, material); m.castShadow = cast; m.receiveShadow = true; return m; };

/* ------------------------------------------------------------------ people */
const G = {}; const cache = new Map();
function limbGeos() {
  if (G.thigh) return G;
  G.thigh = new T.CapsuleGeometry(0.068, 0.3, 3, 8); G.shin = new T.CapsuleGeometry(0.055, 0.3, 3, 8);
  G.uarm = new T.CapsuleGeometry(0.047, 0.2, 3, 8); G.farm = new T.CapsuleGeometry(0.04, 0.2, 3, 8);
  G.torso = new T.CylinderGeometry(0.17, 0.14, 0.52, 12); G.hat = new T.SphereGeometry(0.5, 14, 7, 0, TAU, 0, Math.PI / 2);
  return G;
}
const SKIN = [0xc58c5c, 0x8d5a3a, 0xe0b08a, 0xa9744b], PANTS = 0x2b3240, BOOT = 0x18191b;
function personGeos(vest, skin, hat) {
  const key = vest + "|" + skin + "|" + hat; if (cache.has(key)) return cache.get(key);
  limbGeos(); const k = kit(), I = new T.Matrix4();
  k.box(PANTS, 0.2, 0.2, 0.32, 0, 0.99, 0);
  k.P.push([G.torso, mat(0, 1.33, 0, 0, 0.85, 1, 1.25), vest]);
  for (const y of [1.2, 1.4]) k.P.push([CYL, mat(0, y, 0, 0, 0.31, 0.035, 0.45), 0xe4e8ea]);          // reflective bands
  k.box(0xe4e8ea, 0.02, 0.4, 0.05, 0.145, 1.36, 0.1); k.box(0xe4e8ea, 0.02, 0.4, 0.05, 0.145, 1.36, -0.1);
  k.cylY(skin, 0.05, 0.09, 0, 1.62, 0); k.sph(skin, 0.105, 0.005, 1.725, 0, 1.08);
  k.P.push([G.hat, mat(0, 1.745, 0, 0, 0.25, 0.21, 0.25), hat]); k.cylY(hat, 0.15, 0.014, 0.03, 1.748, 0);
  const body = M.merge(k.P);
  const s = kit(); s.P.push([G.shin, mat(0, -0.2, 0), PANTS]); s.box(BOOT, 0.25, 0.09, 0.115, 0.05, -0.425, 0);
  const f = kit(); f.P.push([G.farm, mat(0, -0.13, 0), skin]); f.sph(skin, 0.047, 0, -0.285, 0);
  const u = kit(); u.P.push([G.uarm, mat(0, -0.14, 0), vest]);
  const t = kit(); t.P.push([G.thigh, mat(0, -0.2, 0), PANTS]);
  const o = { body, shin: M.merge(s.P), farm: M.merge(f.P), uarm: M.merge(u.P), thigh: M.merge(t.P) }; cache.set(key, o); return o;
}
M.person = function (vest, seed, hat) {
  const g = new T.Group(), geo = personGeos(vest, SKIN[seed % SKIN.length], hat || 0xf4f4f1), VC = FC.MAT.vc;
  g.add(mesh(geo.body, VC));
  const limb = (x, y, z, upper, lower, dy) => { const a = new T.Group(); a.position.set(x, y, z); a.add(mesh(upper, VC)); const b = new T.Group(); b.position.y = dy; b.add(mesh(lower, VC)); a.add(b); g.add(a); return [a, b]; };
  const [hipL, kneeL] = limb(0, 0.9, 0.09, geo.thigh, geo.shin, -0.42), [hipR, kneeR] = limb(0, 0.9, -0.09, geo.thigh, geo.shin, -0.42);
  const [shL, elL] = limb(0, 1.5, 0.245, geo.uarm, geo.farm, -0.29), [shR, elR] = limb(0, 1.5, -0.245, geo.uarm, geo.farm, -0.29);
  const sc = 0.94 + (seed * 7 % 10) / 100; g.scale.setScalar(sc);
  g.userData = { j: [hipL, hipR, kneeL, kneeR, shL, shR, elL, elR], tgt: new Float32Array(8), ph: (seed * 1.7) % TAU, walk: 0 };
  return g;
};
/* limb targets per activity: [hipL, hipR, kneeL, kneeR, shoulderL, shoulderR, elbowL, elbowR] (rotation about z; + = forward) */
M.pose = function (g, mode, dt, snap, clock) {
  const u = g.userData, a = u.tgt, ph = u.walk * 4.6 + u.ph, s = Math.sin(ph), c = Math.cos(ph), t = clock + u.ph;
  const walking = mode === "walk" || mode === "push" || mode === "carry";
  if (walking) { a[0] = s * 0.55; a[1] = -s * 0.55; a[2] = -Math.max(0, c) * 0.9 - 0.05; a[3] = -Math.max(0, -c) * 0.9 - 0.05; }
  else if (mode === "seated") { a[0] = a[1] = 1.42; a[2] = a[3] = -1.35; }
  else { a[0] = a[1] = 0; a[2] = a[3] = 0; }
  if (mode === "walk") { a[4] = -s * 0.5; a[5] = s * 0.5; a[6] = 0.3 + Math.max(0, -s) * 0.3; a[7] = 0.3 + Math.max(0, s) * 0.3; }
  else if (mode === "push") { a[4] = a[5] = 0.95; a[6] = a[7] = 0.45; }
  else if (mode === "carry") { a[4] = a[5] = 0.5; a[6] = a[7] = 1.15; }
  else if (mode === "work") { a[4] = 0.8 + Math.sin(t * 7) * 0.28; a[5] = 0.8 + Math.cos(t * 7) * 0.28; a[6] = 1.0 + Math.cos(t * 7) * 0.3; a[7] = 1.0 + Math.sin(t * 7) * 0.3; }
  else if (mode === "reach") { a[4] = 2.1 + Math.sin(t * 5) * 0.25; a[5] = 0.7; a[6] = 0.25; a[7] = 1.0; }
  else if (mode === "bend") { a[4] = a[5] = 1.25; a[6] = a[7] = 0.2; a[0] = a[1] = 0.35; a[2] = a[3] = -0.7; }
  else if (mode === "seated") { a[4] = a[5] = 1.05; a[6] = a[7] = 0.55; }
  else { a[4] = Math.sin(t * 1.3) * 0.05; a[5] = -a[4]; a[6] = a[7] = 0.12; }
  const lam = walking ? 30 : 10;
  for (let i = 0; i < 8; i++) { const j = u.j[i]; j.rotation.z = snap ? a[i] : damp(j.rotation.z, a[i], lam, dt); }
};
M.cart = function () {
  const MAT = FC.MAT, k = kit(), ST = 0x8e959e;
  k.box(ST, 0.95, 0.03, 0.56, 0.95, 0.3, 0); k.box(ST, 0.95, 0.03, 0.56, 0.95, 0.72, 0);
  for (const [x, z] of [[0.5, 0.26], [0.5, -0.26], [1.4, 0.26], [1.4, -0.26]]) { k.box(ST, 0.035, 0.75, 0.035, x, 0.48, z); k.cylZ(0x141414, 0.06, 0.04, x, 0.06, z); }
  k.box(ST, 0.035, 0.32, 0.035, 0.5, 0.98, 0.26); k.box(ST, 0.035, 0.32, 0.035, 0.5, 0.98, -0.26); k.box(0x1b1c1e, 0.04, 0.04, 0.56, 0.5, 1.14, 0);
  k.box(0x2a78d6, 0.55, 0.3, 0.4, 0.95, 0.47, 0);
  const g = new T.Group(); g.add(mesh(M.merge(k.P), MAT.vc));
  const tote = mesh(new T.BoxGeometry(0.55, 0.3, 0.4), MAT.tote); tote.position.set(0.95, 0.89, 0); g.add(tote); g.userData.tote = tote; return g;
};

/* ------------------------------------------------------------------ tractor + box trailer (rear of trailer at local x = 0, cab towards +x) */
M.truck = function (label, stripe, cabHex) {
  const g = new T.Group(), MAT = FC.MAT, k = kit(), DK = 0x2b2d31, RB = 0x121212, HUB = 0xb9bdc3;
  k.box(DK, 13.0, 0.2, 1.0, 6.9, 1.24, 0); k.box(DK, 0.12, 0.14, 2.3, 0.14, 0.72, 0); k.box(DK, 0.1, 0.55, 0.1, 0.14, 0.98, 0.7); k.box(DK, 0.1, 0.55, 0.1, 0.14, 0.98, -0.7);
  for (const s of [-1, 1]) { k.box(DK, 0.14, 0.95, 0.14, 10.6, 0.66, s * 0.85); k.box(DK, 0.32, 0.05, 0.32, 10.6, 0.17, s * 0.85); k.box(DK, 4.1, 0.05, 0.64, 2.9, 1.1, s * 0.96);
    k.box(0xd4d6d9, 5.0, 0.55, 0.04, 7.6, 0.86, s * 1.22); k.box(0x1b1c1e, 0.03, 0.5, 0.6, 0.72, 0.6, s * 0.95);
    for (const x of [1.6, 2.9, 4.2, 14.2, 15.5]) { k.cylZ(RB, 0.52, 0.62, x, 0.52, s * 0.94); k.cylZ(HUB, 0.25, 0.64, x, 0.52, s * 0.94); }
    k.cylZ(RB, 0.52, 0.34, 17.45, 0.52, s * 1.06); k.cylZ(HUB, 0.25, 0.36, 17.45, 0.52, s * 1.06);
    k.cylX(0xc9cdd3, 0.3, 1.25, 16.25, 0.8, s * 1.02); k.box(DK, 0.5, 0.05, 0.3, 17.45, 0.78, s * 1.22); k.box(DK, 1.5, 0.05, 0.66, 14.85, 1.12, s * 0.96);
    k.box(DK, 0.3, 0.04, 0.04, 17.9, 3.3, s * 1.34); k.box(DK, 0.07, 0.52, 0.24, 18.0, 3.05, s * 1.46); }
  k.box(DK, 4.7, 0.3, 0.9, 15.9, 0.96, 0); k.box(0x33363b, 1.1, 0.1, 1.0, 14.6, 1.3, 0);
  k.box(cabHex, 2.9, 1.55, 2.46, 16.65, 1.92, 0); k.box(cabHex, 2.5, 1.12, 2.42, 16.45, 3.24, 0); k.box(cabHex, 2.25, 0.72, 2.36, 16.3, 3.98, 0, 0.2);
  k.box(0x1b1c1e, 0.06, 0.85, 1.9, 18.12, 1.8, 0); k.box(0x33363b, 0.3, 0.45, 2.5, 18.06, 0.9, 0); k.box(0x1b1c1e, 0.34, 0.08, 2.3, 17.86, 3.8, 0);
  k.cylY(0x9aa0a8, 0.08, 2.7, 15.08, 2.65, 1.08); k.box(0x8d9299, 13.62, 0.08, 2.54, 6.8, 1.4, 0); k.box(0x8d9299, 13.62, 0.07, 2.54, 6.8, 4.1, 0);
  g.add(mesh(M.merge(k.P), MAT.paint));
  const gl = kit(); gl.box(0, 0.05, 0.92, 2.16, 17.72, 3.22, 0); gl.box(0, 1.0, 0.7, 0.03, 17.0, 3.22, 1.215); gl.box(0, 1.0, 0.7, 0.03, 17.0, 3.22, -1.215);
  g.add(mesh(M.merge(gl.P), MAT.glassDark, false));
  const li = kit(); for (const s of [-1, 1]) { li.box(0xfff1c8, 0.05, 0.17, 0.42, 18.22, 1.02, s * 0.86); li.box(0xff2414, 0.05, 0.14, 0.36, -0.02, 1.02, s * 0.98); li.box(0xffa01c, 0.05, 0.06, 0.12, 13.62, 4.02, s * 1.1); li.box(0xff2414, 0.05, 0.06, 0.12, -0.02, 4.02, s * 1.1); }
  g.add(mesh(M.merge(li.P), MAT.vehLights, false));
  const tl = new T.MeshStandardMaterial({ map: H.trailerTexture(label, stripe), roughness: 0.42, metalness: 0.1 });
  const body = mesh(new T.BoxGeometry(13.6, 2.66, 2.5), [MAT.white, MAT.black, MAT.white, MAT.white, tl, tl]); body.position.set(6.8, 2.75, 0); g.add(body);
  const door = s => { const p = new T.Group(); p.position.set(-0.01, 2.75, s * 1.27); const dk = kit();
    dk.box(0xf1f1ee, 0.05, 2.6, 1.24, 0, 0, -s * 0.63); dk.cylY(0x9aa0a8, 0.02, 2.6, -0.04, 0, -s * 0.35); dk.cylY(0x9aa0a8, 0.02, 2.6, -0.04, 0, -s * 0.95); dk.box(0xc03a2b, 0.02, 0.1, 1.1, -0.03, -1.15, -s * 0.63);
    p.add(mesh(M.merge(dk.P), MAT.vc)); g.add(p); return p; };
  const dL = door(1), dR = door(-1);
  const cargo = new T.InstancedMesh(new T.BoxGeometry(1.15, 0.8, 0.75), MAT.box, 48); cargo.count = 0; cargo.frustumCulled = false; g.add(cargo);
  for (let i = 0; i < 48; i++) { const col = i % 3, lay = Math.floor(i / 3) % 2, row = Math.floor(i / 6); cargo.setMatrixAt(i, mat(12.9 - row * 1.3, 1.85 + lay * 0.82, (col - 1) * 0.78)); }
  g.userData = { dL, dR, cargo, open: 0 };
  return g;
};
M.setTruckDoors = (g, open) => { g.userData.dL.rotation.y = open * 4.6; g.userData.dR.rotation.y = -open * 4.6; };

/* ------------------------------------------------------------------ counterbalance forklift (forks towards +x) */
M.forklift = function (seed) {
  const g = new T.Group(), MAT = FC.MAT, k = kit(), YL = 0xf2b400, DK = 0x26282c, RB = 0x121212;
  k.box(YL, 1.5, 0.5, 1.06, -0.2, 0.6, 0); k.box(DK, 0.52, 0.86, 1.06, -1.18, 0.72, 0); k.box(YL, 0.85, 0.3, 0.92, -0.45, 1.0, 0); k.cylZ(0xc0c4ca, 0.16, 0.82, -1.2, 1.32, 0);
  k.box(0x1b1c1e, 0.46, 0.1, 0.46, -0.45, 1.2, 0); k.box(0x1b1c1e, 0.1, 0.5, 0.46, -0.7, 1.45, 0); k.box(DK, 0.05, 0.55, 0.05, 0.2, 1.3, 0, 0.45); k.cylX(DK, 0.17, 0.03, 0.08, 1.56, 0);
  for (const [x, z] of [[0.45, 0.5], [0.45, -0.5], [-0.95, 0.5], [-0.95, -0.5]]) k.box(0x1b1c1e, 0.06, 1.25, 0.06, x, 1.74, z, x > 0 ? 0.12 : 0);
  k.box(0x1b1c1e, 1.5, 0.05, 1.06, -0.25, 2.38, 0); for (const z of [-0.3, 0, 0.3]) k.box(0x33363b, 1.4, 0.03, 0.04, -0.25, 2.42, z);
  for (const s of [-1, 1]) { k.cylZ(RB, 0.3, 0.26, 0.55, 0.3, s * 0.5); k.cylZ(YL, 0.14, 0.28, 0.55, 0.3, s * 0.5); k.cylZ(RB, 0.24, 0.2, -0.95, 0.24, s * 0.46); k.cylZ(YL, 0.11, 0.22, -0.95, 0.24, s * 0.46);
    k.box(DK, 0.1, 2.3, 0.1, 0.86, 1.27, s * 0.33); }
  k.box(DK, 0.08, 0.1, 0.72, 0.86, 2.4, 0); k.box(DK, 0.08, 0.1, 0.72, 0.86, 0.3, 0);
  g.add(mesh(M.merge(k.P), MAT.paint));
  const li = kit(); li.box(0xfff1c8, 0.05, 0.1, 0.14, 0.58, 2.2, 0.42); li.box(0xfff1c8, 0.05, 0.1, 0.14, 0.58, 2.2, -0.42); li.box(0xff2414, 0.04, 0.1, 0.2, -1.45, 0.9, 0.35); li.box(0xff2414, 0.04, 0.1, 0.2, -1.45, 0.9, -0.35);
  g.add(mesh(M.merge(li.P), MAT.vehLights, false));
  const inner = new T.Group(); const ik = kit(); for (const s of [-1, 1]) ik.box(0x3a3d43, 0.07, 2.2, 0.07, 0.93, 1.25, s * 0.27); ik.box(0x3a3d43, 0.06, 0.08, 0.6, 0.93, 2.3, 0);
  inner.add(mesh(M.merge(ik.P), MAT.paint)); g.add(inner);
  const carriage = new T.Group(); carriage.position.set(0.98, 0.1, 0); const ck = kit();
  for (const s of [-1, 1]) { ck.box(0x33363b, 1.12, 0.05, 0.11, 0.6, 0.025, s * 0.26); ck.box(0x33363b, 0.05, 0.5, 0.11, 0.05, 0.27, s * 0.26); }
  for (const z of [-0.42, -0.14, 0.14, 0.42]) ck.box(DK, 0.04, 0.95, 0.04, 0.02, 0.62, z); ck.box(DK, 0.05, 0.06, 0.92, 0.02, 0.5, 0); ck.box(DK, 0.05, 0.06, 0.92, 0.02, 1.08, 0);
  carriage.add(mesh(M.merge(ck.P), MAT.paint)); g.add(carriage);
  const load = new T.Group(); load.position.set(0.66, 0.05, 0); carriage.add(load);
  const lp = mesh(new T.BoxGeometry(1.2, 0.14, 1.0), MAT.pallet); lp.position.y = 0.07; load.add(lp);
  const lb = mesh(new T.BoxGeometry(0.6, 0.5, 0.55), MAT.box); lb.position.y = 0.39; load.add(lb);
  const beacon = new T.Mesh(SPH, new T.MeshBasicMaterial({ color: 0xff8a00, toneMapped: false })); beacon.scale.setScalar(0.15); beacon.position.set(-0.7, 2.5, 0); g.add(beacon);
  const driver = M.person(0xf2b400, seed, 0xf2c200); driver.position.set(-0.52, 0.42, 0); driver.scale.multiplyScalar(0.93); g.add(driver);
  g.userData = { carriage, inner, load, beacon, driver, lift: 0 };
  return g;
};
M.setLift = (g, y) => { const u = g.userData; u.lift = y; u.carriage.position.y = 0.1 + y; u.inner.position.y = Math.max(0, y - 1.2); };

/* ------------------------------------------------------------------ roll cage for staged parcels */
M.cageGeo = function () {
  const k = kit(), W = 0.82, D = 0.72, Hh = 1.6;
  k.box(0, W, 0.04, D, 0, 0.16, 0);
  for (const sx of [-1, 1]) for (const sz of [-1, 1]) { k.box(0, 0.03, Hh, 0.03, sx * W / 2, 0.16 + Hh / 2, sz * D / 2); k.cylZ(0, 0.06, 0.04, sx * (W / 2 - 0.08), 0.06, sz * (D / 2 - 0.06)); }
  for (const y of [0.55, 0.95, 1.35, 1.75]) { k.box(0, W, 0.018, 0.018, 0, y, -D / 2); k.box(0, 0.018, 0.018, D, -W / 2, y, 0); k.box(0, 0.018, 0.018, D, W / 2, y, 0); }
  for (const x of [-0.2, 0.2]) k.box(0, 0.014, Hh, 0.014, x, 0.16 + Hh / 2, -D / 2);
  for (const sx of [-1, 1]) k.box(0, 0.014, Hh, 0.014, sx * W / 2, 0.16 + Hh / 2, 0);
  const g = M.merge(k.P); g.deleteAttribute("color"); return g;
};
})();
