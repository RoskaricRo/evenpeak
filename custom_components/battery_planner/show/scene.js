// The 3D picture: house, panels, battery, heat pump and power pole, with moving power flow.
import * as T from "./three.module.min.js";
import { createWeather } from "./weather.js";
const V = (x, y, z) => new T.Vector3(x, y, z), rad = Math.PI / 180;
const rnd = (i) => { const x = Math.sin(i * 127.1 + 11.7) * 43758.5; return x - Math.floor(x); };

export function createScene(canvas, labels, still, avoid = []) { // `avoid`: page elements that no label may cover
  const gl = new T.WebGLRenderer({ canvas, antialias: true, alpha: true });
  gl.shadowMap.enabled = true; gl.shadowMap.type = T.PCFSoftShadowMap;
  gl.toneMapping = T.ACESFilmicToneMapping;
  const scene = new T.Scene(), camera = new T.PerspectiveCamera(27, 1, 1, 100), world = new T.Group();
  scene.add(world);
  const mat = (color, o = {}) => new T.MeshStandardMaterial({ color, roughness: .8, ...o });
  const add = (geo, m, x = 0, y = 0, z = 0, parent = world, shadow = true) => {
    const mesh = new T.Mesh(geo, m); mesh.position.set(x, y, z); mesh.castShadow = shadow; mesh.receiveShadow = true; parent.add(mesh); return mesh;
  };
  const box = (w, h, d) => new T.BoxGeometry(w, h, d);
  const soft = (w, h, d, r = .08) => { // box with rounded edges
    const s = new T.Shape(), a = w / 2 - r, b = h / 2 - r, e = r * .6;
    s.absarc(a, b, r - e, 0, Math.PI / 2).absarc(-a, b, r - e, Math.PI / 2, Math.PI).absarc(-a, -b, r - e, Math.PI, Math.PI * 1.5).absarc(a, -b, r - e, Math.PI * 1.5, Math.PI * 2);
    const g = new T.ExtrudeGeometry(s, { depth: d - 2 * e, bevelEnabled: true, bevelThickness: e, bevelSize: e, bevelSegments: 4, curveSegments: 6 });
    return g.translate(0, 0, -d / 2 + e);
  };

  // Ground: a round piece of land
  const grass = mat("#8db488"), earth = mat("#7a5c45"), stone = mat("#c9c6be");
  add(new T.CylinderGeometry(7.6, 7.6, .3, 96), grass, 0, -.15, 0);
  add(new T.CylinderGeometry(7.6, 6.9, .75, 96), earth, 0, -.68, 0);
  add(new T.CylinderGeometry(6.9, 5.7, .5, 96), mat("#5b4537"), 0, -1.3, 0);
  for (let i = 0; i < 6; i++) add(new T.CylinderGeometry(.34, .36, .06, 9), stone, -1.5 + rnd(i) * .25, .03, 2.3 + i * .78, world, false).scale.z = .75;
  add(box(3.6, .06, 1.7), stone, 2.5, .03, 1.5, world, false);
  // Mountains with snow
  const rock = mat("#8f9ea8", { flatShading: true }), snow = mat("#ffffff", { flatShading: true, roughness: .6 });
  for (const [x, z, r, h, k] of [[-2.6, -5.2, 2.1, 3.5, 6], [.2, -5.7, 1.9, 4.5, 7], [2.6, -5.1, 1.8, 3, 6], [-4.6, -4.2, 1.4, 2.2, 5]]) {
    add(new T.ConeGeometry(r, h, k), rock, x, h / 2, z).rotation.y = k + x;
    add(new T.ConeGeometry(r * .43, h * .43, k), snow, x, h * .795, z).rotation.y = k + x;
  }
  // Spruces
  const leaf = mat("#2f6b52", { flatShading: true }), frost = mat("#4d8a6c", { flatShading: true }), wood = mat("#6b4a35");
  [[-5.9, -1.9, 1.2], [-6.3, -.3, .9], [-5.2, -3, 1], [-6.1, 1.5, 1.05], [4.6, -3.6, 1.1], [5.5, -3, .8], [-4.7, 3.9, .75], [-5.4, 3.1, .95], [3.7, -4.1, .8]].forEach(([x, z, s], i) => {
    add(new T.CylinderGeometry(.07 * s, .1 * s, .4 * s, 7), wood, x, .2 * s, z);
    for (let j = 0; j < 3; j++) add(new T.ConeGeometry((.68 - j * .17) * s, .85 * s, 8), j === 2 ? frost : leaf, x, (.7 + j * .47) * s, z).rotation.y = i + j;
  });

  // House. The roof is only a picture, not your real one.
  const house = new T.Group(); house.position.set(-1.9, 0, -.5); world.add(house);
  const W = 4.6, D = 3.5, H = 2.1, slope = 33 * rad, run = D / 2 + .42, rise = (D / 2) * Math.tan(slope);
  const wall = mat("#f7f1e6", { side: T.DoubleSide }), tile = mat("#6d3b34", { roughness: .7 }), frame = mat("#ffffff", { roughness: .4 });
  const glass = mat("#7fa8bd", { roughness: .08, metalness: .5, emissive: "#ffb648", emissiveIntensity: 0 });
  add(box(W + .12, .22, D + .12), mat("#9a9489"), 0, .11, 0, house);
  const gable = new T.Shape([[-D / 2, 0], [D / 2, 0], [D / 2, H], [0, H + rise], [-D / 2, H]].map((p) => new T.Vector2(...p)));
  add(new T.ExtrudeGeometry(gable, { depth: W, bevelEnabled: false }), wall, -W / 2, 0, 0, house).rotation.y = Math.PI / 2;
  const roofs = [1, -1].map((side) => {
    const g = new T.Group(); g.position.set(0, H + rise + .08, 0); g.rotation.set(side * slope, side < 0 ? Math.PI : 0, 0, "YXZ"); g.rotation.set(slope, side < 0 ? Math.PI : 0, 0, "YXZ"); house.add(g);
    const len = run / Math.cos(slope);
    add(box(W + .7, .14, len), tile, 0, 0, len / 2, g); g.userData.len = len; return g;
  });
  add(new T.CylinderGeometry(.09, .09, W + .7, 10), tile, 0, H + rise + .12, 0, house).rotation.z = Math.PI / 2;
  const cell = new T.MeshPhysicalMaterial({ color: "#12305f", roughness: .22, metalness: .55, clearcoat: 1, clearcoatRoughness: .06, emissive: "#2458b8", emissiveIntensity: .05 });
  const rail = mat("#c6d0d8", { metalness: .8, roughness: .3 }), south = roofs[0], cols = 7, rows = 3, pw = .66, ph = (south.userData.len - .32) / rows;
  for (let c = 0; c < cols; c++) for (let r = 0; r < rows; r++) {
    const x = (c - (cols - 1) / 2) * (pw + .035), z = .2 + ph * (r + .5);
    add(box(pw, .05, ph - .035), rail, x, .13, z, south);
    add(box(pw - .04, .05, ph - .075), cell, x, .137, z, south, false);
    for (let q = 1; q < 4; q++) add(box(.008, .004, ph - .09), rail, x - pw / 2 + (q * pw) / 4, .165, z, south, false);
    add(box(pw - .05, .004, .008), rail, x, .165, z, south, false);
  }
  add(box(.42, 1.1, .42), mat("#a5604f"), 1.35, H + rise + .05, -.75, house); add(box(.54, .1, .54), stone, 1.35, H + rise + .62, -.75, house);
  const window3 = (x, y, z, w, h, turn = 0) => {
    const g = new T.Group(); g.position.set(x, y, z); g.rotation.y = turn; house.add(g);
    add(box(w + .14, h + .14, .08), frame, 0, 0, 0, g); add(box(w, h, .06), glass, 0, 0, .03, g, false);
    add(box(.04, h, .04), frame, 0, 0, .06, g, false); add(box(w, .04, .04), frame, 0, h * .12, .06, g, false); add(box(w + .24, .06, .2), stone, 0, -h / 2 - .09, .07, g);
  };
  window3(-1.6, 1.22, D / 2, .8, .85); window3(-.35, 1.22, D / 2, .8, .85); window3(1.75, 1.22, D / 2, .62, .85);
  window3(W / 2, 1.22, -.75, .85, .85, Math.PI / 2); window3(W / 2, 2.55, 0, .6, .55, Math.PI / 2);
  add(box(.78, 1.62, .08), frame, .78, .98, D / 2, house); add(box(.64, 1.5, .08), mat("#7b4a2f", { roughness: .5 }), .78, .96, D / 2 + .03, house);
  add(box(1.15, .14, .6), stone, .78, .1, D / 2 + .3, house); add(box(1.2, .07, .65), tile, .78, 1.98, D / 2 + .3, house);
  const lamp = new T.PointLight("#ffb860", 0, 7, 1.6); lamp.position.set(-2.4, 1.3, 3); world.add(lamp);

  // Inverter on the wall, heat pump beside the house
  add(soft(.56, .78, .2), mat("#eef2f4", { roughness: .35 }), .55, 1.3, .55).rotation.y = Math.PI / 2;
  const ok = new T.MeshBasicMaterial({ color: "#23e0a0" }); add(box(.02, .1, .2), ok, .66, 1.45, .55, world, false);
  const pump = new T.Group(); pump.position.set(-4.95, 0, .35); pump.rotation.y = .12; world.add(pump);
  add(soft(1.1, .95, .5), mat("#e8ecee", { roughness: .4 }), 0, .55, 0, pump); add(new T.CylinderGeometry(.35, .35, .04, 32), mat("#2a343b"), -.15, .56, .25, pump).rotation.x = Math.PI / 2;
  const fan = new T.Group(); fan.position.set(-.15, .56, .285); pump.add(fan);
  for (let i = 0; i < 4; i++) { const b = add(box(.3, .1, .015), rail, 0, 0, 0, fan, false); b.geometry.translate(.16, 0, 0); b.rotation.set(.35, 0, i * Math.PI / 2, "ZXY"); }

  // Battery: ten modules in a glass front
  const bat = new T.Group(); bat.position.set(2.7, 0, 1.35); bat.rotation.y = .1; world.add(bat);
  const shell = mat("#f4f6f7", { roughness: .28, metalness: .1 });
  add(box(1.5, .1, .95), stone, 0, .08, 0, bat); add(soft(1.4, 2.95, .72, .12), shell, 0, 1.6, -.06, bat);
  add(soft(1.14, 2.6, .1, .08), mat("#0f1a20", { roughness: .5 }), 0, 1.6, .3, bat);
  const cells = Array.from({ length: 10 }, (_, i) => add(soft(.98, .2, .1, .05), mat("#0c3b30", { emissive: "#1fe0a4", emissiveIntensity: 0, roughness: .35 }), 0, .46 + i * .253, .345, bat, false));
  const glow = new T.PointLight("#28e6aa", 0, 4, 1.8); glow.position.set(2.8, 1.3, 2.5); world.add(glow);

  // Pole and wires
  const pole = new T.Group(); pole.position.set(5.5, 0, -1.2); pole.rotation.y = -.5; world.add(pole);
  add(new T.CylinderGeometry(.08, .12, 4.5, 12), wood, 0, 2.25, 0, pole); add(box(1.7, .13, .13), wood, 0, 3.95, 0, pole); add(box(1.1, .1, .1), wood, 0, 3.4, 0, pole);
  for (const x of [-.72, 0, .72]) add(new T.CylinderGeometry(.06, .08, .2, 10), mat("#dfe9ee", { roughness: .2 }), x, x ? 4.1 : 4.58, 0, pole);

  // Flows
  const sunPos = V(0, 0, 0), sun = new T.Mesh(new T.SphereGeometry(.62, 32, 20), new T.MeshBasicMaterial({ color: "#ffc42e", toneMapped: false })); world.add(sun);
  const halo = (() => { const c = document.createElement("canvas"); c.width = c.height = 128; const g = c.getContext("2d"), r = g.createRadialGradient(64, 64, 0, 64, 64, 64); r.addColorStop(0, "#fff"); r.addColorStop(.25, "#ffffff90"); r.addColorStop(1, "#fff0"); g.fillStyle = r; g.fillRect(0, 0, 128, 128); return new T.CanvasTexture(c); })();
  const sprite = (color, size, parent) => { const s = new T.Sprite(new T.SpriteMaterial({ map: halo, color, transparent: true, depthWrite: false, toneMapped: false })); s.scale.setScalar(size); parent.add(s); return s; };
  const weather = createWeather(world, halo, still), white = new T.Color("#f4f8fb"), haze = new T.Fog("#dfe6ea", 1, 2);
  const sunHalo = sprite("#ffd76a", 4.2, world); sunHalo.material.opacity = .75;
  const roofPoint = V(-1.2, 3.05, .75), inv = V(.7, 1.3, .55), poleTop = V(4.85, 4.12, -1.55);
  const make = (color, points, tube = .035) => {
    const g = new T.Group(); world.add(g);
    const f = { g, color, tube, dots: [], kw: 0, back: false, line: new T.Mesh(new T.BufferGeometry(), new T.MeshBasicMaterial({ color, transparent: true, opacity: .45, toneMapped: false })) };
    g.add(f.line);
    for (let i = 0; i < 14; i++) { const d = new T.Mesh(new T.SphereGeometry(.075, 12, 8), new T.MeshBasicMaterial({ color, toneMapped: false })); sprite(color, .42, d).material.opacity = .7; g.add(d); f.dots.push(d); }
    f.path = (p, tension = .5) => { f.curve = new T.CatmullRomCurve3(p, false, "catmullrom", tension); f.line.geometry.dispose(); f.line.geometry = new T.TubeGeometry(f.curve, 60, tube, 8); f.len = f.curve.getLength(); };
    if (points) f.path(points); return f;
  };
  const flows = {
    sun: make("#ffb300", null, .02),
    roof: make("#ffb300", [roofPoint, V(.42, 2.75, .95), V(.62, 2.1, .7), inv], .03),
    bat: make("#12c48f", [V(.7, .95, .55), V(.75, .2, .62), V(1, .1, 1.3), V(1.6, .1, 1.95), V(2.4, .1, 2.05), V(2.65, .3, 1.75)]),
    grid: make("#2f86f0", [poleTop, V(3.6, 3.05, -.7), V(2, 2.15, .1), V(.72, 1.62, .55)]),
    house: make("#e9f3f8", [V(.62, 1, .7), V(.68, .22, 1.3), V(-.2, .1, 1.75), V(-1.12, .12, 2.05), V(-1.12, .3, 1.5)], .025),
  };
  const out = new T.Mesh(new T.TubeGeometry(new T.CatmullRomCurve3([V(5.5, 4.65, -1.2), V(8, 3.9, -2.8), V(11, 4.4, -4.6)]), 30, .018, 6), mat("#3c4650")); world.add(out);

  // Light
  const day = new T.DirectionalLight("#fff", 3); day.castShadow = true; day.shadow.mapSize.set(2048, 2048); day.shadow.radius = 5; day.shadow.bias = -.0006; day.shadow.normalBias = .03;
  Object.assign(day.shadow.camera, { left: -9, right: 9, top: 9, bottom: -9, near: 1, far: 40 }); scene.add(day);
  const sky = new T.HemisphereLight("#cfe6ff", "#8a7a66", 1.2); scene.add(sky);
  const env = new T.Scene(), dome = new T.Mesh(new T.SphereGeometry(20, 24, 16), new T.ShaderMaterial({ side: T.BackSide, uniforms: { a: { value: new T.Color() }, b: { value: new T.Color() } }, vertexShader: "varying vec3 p;void main(){p=position;gl_Position=projectionMatrix*modelViewMatrix*vec4(position,1.);}", fragmentShader: "varying vec3 p;uniform vec3 a,b;void main(){float h=normalize(p).y;gl_FragColor=vec4(mix(b,a,smoothstep(-.1,.7,h))*(1.+1.6*smoothstep(.75,.98,h)),1.);}" }));
  env.add(dome); const pm = new T.PMREMGenerator(gl); let envMap;

  // View: drag sideways to turn
  let turn = 0, want = 0, drag = null, wide = 1, running = false, last = 0, clock = 0, spin = 0;
  const place = () => {
    const small = wide < 1.15, dist = small ? 34 / Math.max(.55, wide) * .87 : 29; haze.near = dist - 5; haze.far = dist + 13;
    const a = turn + (small ? .24 : .3), up = 21 * rad;
    camera.position.set(Math.sin(a) * Math.cos(up) * dist, Math.sin(up) * dist + 1.5, Math.cos(a) * Math.cos(up) * dist);
    camera.lookAt(0, small ? 3.3 : 2.05, 0);
    const r = V(1, 0, 0).applyQuaternion(camera.quaternion); if (!small) camera.position.addScaledVector(r, -Math.min(3.4, (wide - 1.15) * 3.6)); camera.updateMatrixWorld();
  };
  // Every label has a few places around its object. The set of places with the least overlap wins.
  const spots = {
    sun: { at: () => sunPos, r: () => .7 * sun.scale.x, places: ["right", "left", "below", "above"] },
    grid: { at: () => V(5.5, 4.65, -1.2), r: () => .1, places: ["above", "right", "left", "foot"] },
    battery: { at: () => V(2.75, 3.2, 1.35), r: () => .1, places: ["above", "foot"] },
    house: { at: () => V(-3.4, .35, 3.7), r: () => 0, places: ["above", "foot"] },
  };
  const names = Object.keys(spots).filter((k) => labels[k]), foot = { grid: () => V(5.5, -.1, -.9), battery: () => V(2.9, -.1, 2.1), house: () => V(-3.4, -.6, 4.6) };
  let boxes = {}, fixed = [], chosen = null;
  const measure = () => {
    const o = canvas.getBoundingClientRect(); boxes = {};
    for (const k of names) { const e = labels[k].firstElementChild; if (e.offsetWidth) boxes[k] = [e.offsetWidth, e.offsetHeight]; }
    fixed = avoid.map((e) => e.getBoundingClientRect()).filter((b) => b.width).map((b) => [b.left - o.left, b.top - o.top, b.right - o.left, b.bottom - o.top]);
  };
  const both = (a, b, pad) => Math.max(0, Math.min(a[2], b[2]) - Math.max(a[0], b[0]) + pad) * Math.max(0, Math.min(a[3], b[3]) - Math.max(a[1], b[1]) + pad);
  const putLabels = (w, h) => {
    const px = (v) => { const p = v.clone().project(camera); return [(p.x + 1) / 2 * w, (1 - p.y) / 2 * h]; }, side = V(1, 0, 0).applyQuaternion(camera.quaternion);
    const shown = names.filter((k) => boxes[k]), sunAt = px(sunPos), sunR = Math.abs(px(sunPos.clone().addScaledVector(side, .62 * sun.scale.x))[0] - sunAt[0]), disc = [sunAt[0] - sunR, sunAt[1] - sunR, sunAt[0] + sunR, sunAt[1] + sunR];
    const options = shown.map((k) => {
      const s = spots[k], c = s.at(), [x, y] = px(c), r = Math.abs(px(c.clone().addScaledVector(side, s.r()))[0] - x) + 8, [bw, bh] = boxes[k];
      return s.places.map((place, n) => {
        let [cx, cy] = place === "right" ? [x + r + bw / 2, y] : place === "left" ? [x - r - bw / 2, y] : place === "above" ? [x, y - r - bh / 2] : [x, y + r + bh / 2];
        if (place === "foot") { const f = px(foot[k]()); [cx, cy] = [f[0], f[1] + bh / 2]; }
        cx = Math.min(w - bw / 2 - 6, Math.max(bw / 2 + 6, cx)); cy = Math.min(h - bh / 2 - 6, Math.max(bh / 2 + 6, cy));
        const box = [cx - bw / 2, cy - bh / 2, cx + bw / 2, cy + bh / 2];
        return { box, cx, bottom: cy + bh / 2, cost: n * 260 + 8 * both(box, disc, 2) + 12 * fixed.reduce((t, f) => t + both(box, f, 4), 0) };
      });
    });
    let best = null, least = Infinity, kept = Infinity; const pick = [];
    const cost = (set) => set.reduce((t, n, i) => { const a = options[i][n]; t += a.cost; for (let j = 0; j < i; j++) t += 20 * both(a.box, options[j][set[j]].box, 8); return t; }, 0);
    const search = (i) => { if (i === shown.length) { const c = cost(pick); if (c < least) { least = c; best = [...pick]; } return; } for (let n = 0; n < options[i].length; n++) { pick[i] = n; search(i + 1); } };
    search(0); if (chosen && chosen.key === shown.join()) kept = cost(chosen.set);
    if (kept > least + 500) chosen = { key: shown.join(), set: best }; // only move a label when it clearly helps
    shown.forEach((k, i) => {
      const o = options[i][chosen.set[i]], el = labels[k], [x, y] = px(spots[k].at()), was = el._off || [o.cx - x, o.bottom - y], ease = still || !el._off ? 1 : .22;
      el._off = [was[0] + (o.cx - x - was[0]) * ease, was[1] + (o.bottom - y - was[1]) * ease]; el.style.transform = `translate(${(x + el._off[0]).toFixed(1)}px,${(y + el._off[1]).toFixed(1)}px)`;
    });
  };
  const draw = () => {
    place(); gl.render(scene, camera);
    const w = canvas.clientWidth, h = canvas.clientHeight;
    putLabels(w, h);
  };
  const move = (dt) => {
    clock += dt; turn += (want + (drag ? 0 : Math.sin(clock * .22) * .09) - turn) * Math.min(1, dt * 4); spin += dt * 9; fan.rotation.z = spin; weather.step(dt);
    for (const f of Object.values(flows)) {
      if (f.kw < .05 || !f.curve) continue;
      const n = Math.min(14, Math.max(2, Math.round(f.len / .62)));
      f.at = ((f.at || 0) + dt * (.5 + f.kw * .22) / f.len) % 1;
      f.dots.forEach((d, i) => { d.visible = i < n; if (i < n) { let u = (f.at + i / n) % 1; if (f.back) u = 1 - u; d.position.copy(f.curve.getPointAt(u)); } });
    }
  };
  let pending = 0;
  const loop = (t) => { if (!running) return; pending = requestAnimationFrame(loop); if (t - last < 30) return; const dt = Math.min(.1, (t - last) / 1000); last = t; move(dt); draw(); };
  canvas.addEventListener("pointerdown", (e) => { drag = [e.clientX, want]; canvas.setPointerCapture(e.pointerId); });
  canvas.addEventListener("pointermove", (e) => { if (drag) { want = Math.max(-1.1, Math.min(1.1, drag[1] - (e.clientX - drag[0]) * .006)); if (still) { turn = want; draw(); } } });
  for (const n of ["pointerup", "pointercancel"]) canvas.addEventListener(n, () => (drag = null));

  return {
    size() { const w = canvas.clientWidth, h = canvas.clientHeight; if (!w || !h) return; wide = w / h; gl.setPixelRatio(Math.min(2, devicePixelRatio)); gl.setSize(w, h, false); camera.aspect = wide; camera.fov = 27; camera.updateProjectionMatrix(); measure(); draw(); },
    turnBy(a) { want = Math.max(-1.1, Math.min(1.1, want + a)); if (still) { turn = want; draw(); } },
    stop() { running = false; envMap?.dispose(); pm.dispose(); scene.traverse((o) => { o.geometry?.dispose(); for (const m of [o.material].flat()) m?.dispose?.(); }); gl.dispose(); gl.forceContextLoss(); },
    run(on) { if (still) return; if (on && !running) { running = true; last = performance.now(); cancelAnimationFrame(pending); pending = requestAnimationFrame(loop); } else running = on; },
    // now: {hour, rise, set, pv, load, battery (plus = charging), grid, soc}, in kW, and sky: the kind of weather or null
    update(now, dark) {
      const grey = now.sky?.grey || 0, snowy = now.sky?.white || 0;
      const night = now.hour < now.rise || now.hour > now.set, ar = Math.min(1, Math.max(0, (now.hour - now.rise) / (now.set - now.rise || 1)));
      sunPos.set(night ? 4.4 : 4.6 - ar * 8.2, night ? 7 : 5.2 + Math.sin(ar * Math.PI) * 1.9, night ? -3 : -.6);
      sun.position.copy(sunPos); sunHalo.position.copy(sunPos); sun.scale.setScalar(night ? .62 : 1);
      sun.material.color.set(night ? "#e9eeff" : "#ffc42e"); sunHalo.material.color.set(night ? "#9fb2ff" : "#ffd76a"); sunHalo.material.opacity = (night ? .35 : .75) * (1 - grey * .85);
      sun.material.color.lerp(new T.Color(night ? "#5b6688" : "#f1ead2"), grey * .8); sun.visible = grey < .9;
      day.position.set(sunPos.x * 1.5, sunPos.y * 1.5, night ? 5 : 8); day.intensity = (night ? .7 : dark ? 2.4 : 3.1) * (1 - grey * .62); day.color.set(night ? grey > .3 ? "#aab4d4" : "#8fa6ff" : ar < .25 || ar > .75 ? "#ffd9a8" : "#fff4e0");
      sky.intensity = (night ? .55 : dark ? .55 : .75) * (1 + grey * .5); sky.color.set(night ? grey > .3 ? "#7c87ad" : "#5c72c8" : "#cfe6ff"); sky.groundColor.set(night ? "#151a30" : "#8a7a66");
      dome.material.uniforms.a.value.set(night ? "#16204a" : "#8fc7ee"); dome.material.uniforms.b.value.set(night ? "#2a2f55" : "#f3ead6");
      if (!night) { dome.material.uniforms.a.value.lerp(new T.Color("#a9b6c0"), grey); dome.material.uniforms.b.value.lerp(new T.Color("#ccd3d8"), grey); }
      weather.set(now.sky || null, night, dark); haze.color.set(night ? "#3a4259" : dark ? "#75868f" : "#dde4e8"); scene.fog = now.sky?.fog ? haze : null;
      envMap?.dispose(); envMap = pm.fromScene(env, .04).texture; scene.environment = envMap; scene.environmentIntensity = night ? .5 : .65;
      grass.color.set(night ? "#4f7463" : "#6f9f62").lerp(white, snowy * .92); tile.color.set("#6d3b34").lerp(white, snowy * .9); leaf.color.set("#2f6b52").lerp(white, snowy * .3); frost.color.set("#4d8a6c").lerp(white, snowy * .8); glass.emissiveIntensity = night ? 1.5 : 0; lamp.intensity = night ? 14 : 0; glow.intensity = night ? 5 : 0;
      cell.emissiveIntensity = night ? 0 : .05 + now.pv * .035; gl.toneMappingExposure = night ? 1.05 : .9;
      cells.forEach((c, i) => { const part = Math.min(1, Math.max(0, now.soc / 10 - i)); c.material.emissiveIntensity = part * (night ? .75 : .3); c.material.color.set(part ? "#0b9a70" : "#17303a"); });
      flows.sun.path([sunPos.clone().add(V(0, -.7, 0)), sunPos.clone().lerp(roofPoint, .5).add(V(.3, .1, .4)), roofPoint]);
      const kw = { sun: now.pv, roof: now.pv, bat: Math.abs(now.battery), grid: Math.abs(now.grid), house: now.load };
      for (const [k, f] of Object.entries(flows)) { f.kw = kw[k]; f.dots.forEach((d) => (d.visible = false)); f.line.material.opacity = f.kw < .05 ? .16 : .5; f.back = k === "bat" ? now.battery < 0 : k === "grid" && now.grid < 0; f.g.visible = k !== "sun" && k !== "roof" || now.pv > .05; }
      move(.4); measure(); draw();
    },
  };
}
