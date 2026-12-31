// Weather around the 3D house: clouds, rain, snow, hail, fog, wind and lightning. Decoration only.
import * as T from "./three.module.min.js";
const rnd = (i) => { const x = Math.sin(i * 91.7 + 4.3) * 43758.5; return x - Math.floor(x); };

// The states a Home Assistant weather entity can have. clouds: how many; grey: how much of the sun they take away.
const KINDS = {
  sunny: { say: "Sunny" }, "clear-night": { say: "Clear sky" },
  partlycloudy: { say: "Partly cloudy", clouds: 3, grey: .1 }, cloudy: { say: "Cloudy", clouds: 7, grey: .6 },
  fog: { say: "Fog", clouds: 2, grey: .7, fog: 1 },
  rainy: { say: "Rain", clouds: 7, grey: .75, rain: 900 }, pouring: { say: "Heavy rain", clouds: 7, grey: .95, rain: 2000 },
  "snowy-rainy": { say: "Snow and rain", clouds: 7, grey: .7, rain: 450, snow: 260, white: .55 },
  snowy: { say: "Snow", clouds: 7, grey: .55, snow: 620, white: 1 }, hail: { say: "Hail", clouds: 7, grey: .85, hail: 260 },
  lightning: { say: "Thunderstorm", clouds: 7, grey: 1, bolt: true }, "lightning-rainy": { say: "Thunderstorm with rain", clouds: 7, grey: 1, rain: 1500, bolt: true },
  windy: { say: "Windy", clouds: 2, wind: true }, "windy-variant": { say: "Windy and cloudy", clouds: 6, grey: .45, wind: true },
};
export const kindOf = (w) => (w && KINDS[w.state]) || null;
// The background behind the picture: top and bottom colour, or null for the usual sky
export const skyOf = (kind, night, dark) => !(kind?.grey > .3) ? null : night ? ["#141a2c", "#3a4259"] : dark ? ["#2f3e4a", "#5d707c"] : kind.grey > .8 || kind.snow ? ["#8b9dab", "#c3ced5"] : ["#9db0bd", "#d5dee3"];

export function createWeather(world, halo, still) {
  const R = 7.3, TOP = 7.4, clouds = [], puff = new T.IcosahedronGeometry(1, 3), cloudMat = new T.MeshStandardMaterial({ roughness: 1 });
  const m = new T.Matrix4();
  [[-4.6, 6.9, -2.4, 1.1], [1.4, 7.4, -2.8, 1.25], [5.2, 6.5, -1.8, .95], [-1.6, 7.7, -1.2, .95], [3.4, 7.7, -.6, .85], [-6.4, 7.5, -.8, .8], [-.2, 6.6, -4, 1.1]].forEach(([x, y, z, s], n) => {
    const c = new T.InstancedMesh(puff, cloudMat, 6);
    [[0, 0, 0, .72], [.8, -.1, .1, .55], [-.82, -.12, .05, .52], [.38, .3, -.1, .52], [-.4, .22, .12, .5], [1.35, -.24, 0, .3]].forEach(([a, b, d, r], i) => { r *= .9 + rnd(n * 7 + i) * .22; c.setMatrixAt(i, m.makeScale(r * 1.12, r * .72, r * .85).setPosition(a, b, d)); });
    c.position.set(x, y, z); c.userData = { x, s, speed: .1 + rnd(n) * .08 }; c.visible = false; world.add(c); clouds.push(c);
  });

  // Things that fall. They start again at the top, and stay above the round piece of land.
  const place = (p, i, any) => { const a = Math.random() * Math.PI * 2, r = Math.sqrt(Math.random()) * R; p[i * 3] = Math.cos(a) * r; p[i * 3 + 2] = Math.sin(a) * r; p[i * 3 + 1] = any ? Math.random() * TOP : TOP; };
  const points = (n, size, color) => {
    const g = new T.BufferGeometry(), at = new Float32Array(n * 3); for (let i = 0; i < n; i++) place(at, i, true);
    g.setAttribute("position", new T.BufferAttribute(at, 3));
    const o = new T.Points(g, new T.PointsMaterial({ map: flake, size, color, transparent: true, depthWrite: false, toneMapped: false })); o.frustumCulled = o.visible = false; world.add(o); return { o, at };
  };
  const lines = (n, color, opacity) => {
    const g = new T.BufferGeometry(), at = new Float32Array(n * 3), ends = new Float32Array(n * 6); for (let i = 0; i < n; i++) place(at, i, true);
    g.setAttribute("position", new T.BufferAttribute(ends, 3));
    const o = new T.LineSegments(g, new T.LineBasicMaterial({ color, transparent: true, opacity, depthWrite: false, toneMapped: false })); o.frustumCulled = o.visible = false; world.add(o); return { o, at, ends };
  };
  // Rain: short, half-transparent streaks that fade out towards the top. Each has its own length and strength, so some look far away.
  const LEAN = .1, streaks = (n) => {
    const f = lines(n, "#ffffff", 1), shade = new Float32Array(n * 8).fill(1); f.long = new Float32Array(n);
    for (let i = 0; i < n; i++) { const near = rnd(i + .5); f.long[i] = .2 + near * .22; shade[i * 8 + 3] = .3 + near * .45; shade[i * 8 + 7] = 0; }
    f.o.geometry.setAttribute("color", new T.BufferAttribute(shade, 4)); f.o.material.vertexColors = true; return f;
  };
  // Small rings where drops reach the ground
  const RINGS = 90, rings = new T.InstancedMesh(new T.RingGeometry(.72, 1, 14).rotateX(-Math.PI / 2), new T.MeshBasicMaterial({ color: "#ffffff", transparent: true, opacity: .4, depthWrite: false, toneMapped: false }), RINGS);
  rings.frustumCulled = rings.visible = false; world.add(rings);
  const ringAt = new Float32Array(RINGS * 3), age = Float32Array.from({ length: RINGS }, () => Math.random()); for (let i = 0; i < RINGS; i++) place(ringAt, i);
  const splash = (dt) => { for (let i = 0; i < rings.count; i++) { if ((age[i] += dt * 2.6) > 1) { age[i] = 0; place(ringAt, i); } const s = .02 + age[i] * .1; rings.setMatrixAt(i, m.makeScale(s, 1, s).setPosition(ringAt[i * 3] * .93, .04, ringAt[i * 3 + 2] * .93)); } rings.instanceMatrix.needsUpdate = true; };
  const flake = (() => { const c = document.createElement("canvas"); c.width = c.height = 32; const g = c.getContext("2d"), r = g.createRadialGradient(16, 16, 0, 16, 16, 16); r.addColorStop(0, "#fff"); r.addColorStop(.6, "#fff"); r.addColorStop(1, "#fff0"); g.fillStyle = r; g.fillRect(0, 0, 32, 32); return new T.CanvasTexture(c); })();
  const snow = points(620, .21, "#ffffff"), hail = points(260, .11, "#f4fbff"), rain = streaks(2000), wind = lines(34, "#ffffff", .6);
  const mist = Array.from({ length: 7 }, (_, i) => {
    const s = new T.Sprite(new T.SpriteMaterial({ map: halo, transparent: true, opacity: .5, depthWrite: false, toneMapped: false })); s.scale.set(8, 2.4, 1);
    s.position.set(-6 + i * 2, .8 + rnd(i) * 1.5, i % 2 ? 3.4 : -1.5); s.userData.x = s.position.x; s.visible = false; world.add(s); return s;
  });
  const bolt = (() => {
    const p = [[0, 0], [-.35, -1.1], [.1, -1.2], [-.4, -2.4], [.02, -2.45], [-.5, -4]].map(([x, y]) => new T.Vector3(x, y, 0)), g = new T.Group(), c = new T.MeshBasicMaterial({ color: "#fff3b0", toneMapped: false });
    p.slice(1).forEach((b, i) => { const a = p[i], d = b.clone().sub(a), s = new T.Mesh(new T.CylinderGeometry(.03, .055, d.length() + .04, 6), c); s.position.copy(a).addScaledVector(d, .5); s.quaternion.setFromUnitVectors(new T.Vector3(0, 1, 0), d.normalize()); g.add(s); });
    g.visible = false; world.add(g); return g;
  })();
  const flash = new T.PointLight("#dfe6ff", 0, 30, 1); flash.position.set(1.5, 8, -1); world.add(flash);

  let kind = null, clock = 0, next = 3, strike = -1;
  const drawLines = (f, n, dx, dy) => { for (let i = 0; i < n; i++) { const a = i * 3, b = i * 6; f.ends[b] = f.at[a]; f.ends[b + 1] = f.at[a + 1]; f.ends[b + 2] = f.at[a + 2]; const l = f.long ? f.long[i] : 1; f.ends[b + 3] = f.at[a] + dx * l; f.ends[b + 4] = f.at[a + 1] + dy * l; f.ends[b + 5] = f.at[a + 2]; } f.o.geometry.attributes.position.needsUpdate = true; };
  const fall = (f, n, speed, side, sway = 0) => { for (let i = 0; i < n; i++) { const a = i * 3; f.at[a] += (side + (sway ? Math.sin(clock * 1.3 + i) * sway : 0)) * speed[2]; f.at[a + 1] -= (speed[0] + (i % 7) * speed[1]) * speed[2]; if (f.at[a + 1] < .05) { const under = f.at[a + 1]; place(f.at, i); f.at[a + 1] += (under - .05) % TOP; } } };
  return {
    set(k, night, dark) {
      kind = k; const g = k?.grey || 0;
      clouds.forEach((c, i) => (c.visible = i < (k?.clouds || 0)));
      cloudMat.color.set(night ? "#8a90a3" : "#ffffff").lerp(new T.Color(night ? "#5a5f70" : "#76838f"), Math.max(0, g - .45) * 1.5);
      cloudMat.emissive.set(night ? "#39405a" : "#aebccb"); cloudMat.emissiveIntensity = night ? .55 : .42 - g * .2;
      for (const [f, n] of [[snow, k?.snow], [hail, k?.hail]]) { f.o.visible = !!n; f.o.geometry.setDrawRange(0, n || 0); }
      rain.o.visible = !!k?.rain; rain.o.geometry.setDrawRange(0, (k?.rain || 0) * 2); wind.o.visible = !!k?.wind;
      rings.visible = !!k?.rain; rings.count = Math.min(RINGS, Math.round((k?.rain || 0) / 20));
      for (const x of [rain.o, rings]) x.material.color.set(night ? "#b9cdee" : dark ? "#dcebf6" : "#ffffff"); wind.o.material.color.set(night || dark ? "#c8d6ea" : "#ffffff");
      for (const s of mist) { s.visible = !!k?.fog; s.material.color.set(night ? "#6d7896" : dark ? "#a9b7c0" : "#eef2f4"); }
      bolt.visible = !!k?.bolt && still; bolt.position.set(4, 6.4, -2.6); flash.intensity = 0;
      this.step(0);
    },
    // Lightning: at most one soft flash in 6 seconds
    step(dt) {
      if (!kind) return; clock += dt;
      const fast = kind.wind ? 6 : 1;
      for (const c of clouds) { if (!c.visible) continue; const u = c.userData; u.x += dt * u.speed * fast; if (u.x > 7.6) u.x = -7.6; c.position.x = u.x; c.scale.setScalar(Math.max(.01, u.s * Math.min(1, (7.6 - Math.abs(u.x)) / 1.6))); }
      if (kind.snow) { fall(snow, kind.snow, [.75, .09, dt], .12, .3); snow.o.geometry.attributes.position.needsUpdate = true; }
      if (kind.hail) { fall(hail, kind.hail, [8, .4, dt], .4); hail.o.geometry.attributes.position.needsUpdate = true; }
      if (kind.rain) { fall(rain, kind.rain, [8.5, .15, dt], 9 * LEAN); drawLines(rain, kind.rain, -LEAN, 1); splash(dt); }
      if (kind.wind) { for (let i = 0; i < 34; i++) { const a = i * 3; wind.at[a] += dt * (5 + i % 5); if (wind.at[a] > 7) { place(wind.at, i, true); wind.at[a] = -7; } } drawLines(wind, 34, -1.1, 0); }
      if (kind.fog) for (const [i, s] of mist.entries()) s.position.x = s.userData.x + Math.sin(clock * .12 + i * 1.7) * 1.4;
      if (kind.bolt && !still) {
        if (strike < 0 && clock > next) { strike = 0; bolt.position.set(2 + Math.random() * 3.4, 6.4, -2.6); }
        if (strike >= 0) { strike += dt; const on = strike < .5; bolt.visible = strike < .28; flash.intensity = on ? 60 * (1 - strike / .5) : 0; if (!on) { strike = -1; next = clock + 6 + Math.random() * 6; } }
      }
    },
  };
}
