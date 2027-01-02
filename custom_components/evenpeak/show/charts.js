// The graphs of the energy page, drawn as SVG without a library.
const N = 96, k = (v, n = 1) => (v == null ? "" : v.toFixed(n));
export const clock = (i) => String(i >> 2).padStart(2, 0) + ":" + String((i % 4) * 15).padStart(2, 0);
export const dayName = (d, o = { weekday: "short", day: "numeric" }) => new Date(d + "T12:00:00Z").toLocaleDateString("en-GB", { ...o, timeZone: "UTC" });

// One day from the server -> 96 quarter hours in kW. `p` marks values of our plan.
export function model(day) {
  return day.slots.map((s) => {
    const v = s?.real || s?.plan; if (!s) return { has: false };
    const [pv, load, grid, bat, soc] = v || [];
    return {
      has: !!v, p: !s.real, real: !!s.real, price: s.price, fc: s.solar == null ? null : s.solar / 1000, hfc: s.house == null ? null : s.house / 1000, soc: s.real ? soc : null, sim: s.sim ?? s.plan?.[4] ?? null,
      ...(v ? { pv: pv / 1000, load: load / 1000, grid: Math.max(0, grid) / 1000, sell: Math.max(0, -grid) / 1000, give: Math.max(0, bat) / 1000, store: Math.max(0, -bat) / 1000 } : {}),
    };
  });
}
export const sum = (D, f) => D.reduce((t, r) => t + (f(r) || 0) / 4, 0);
// 1 cheap, 2 middle, 3 expensive, compared with the other prices of the same day
export const level = (D, price) => { const p = D.map((r) => r.price).filter((x) => x != null), lo = Math.min(...p), range = Math.max(...p) - lo; return price <= lo + range * .13 ? 1 : price < lo + range * .67 ? 2 : 3; };

// Neighbours that belong together: [first, last + 1]
const runs = (D, ok) => { const out = []; D.forEach((r, i) => { if (!ok(r, i)) return; const l = out.at(-1); l && l[1] === i ? (l[1] = i + 1) : out.push([i, i + 1]); }); return out; };
const wide = (X, a, b) => [X(a), ...slots(a, b).map((i) => X(i + .5)), X(b)];
const slots = (a, b) => Array.from({ length: b - a }, (_, i) => a + i);

// A smooth line that never goes above or below the real points (monotone cubic)
function curve(p, first = "M") {
  const n = p.length, s = [], m = [], f = (v) => +v.toFixed(1);
  for (let i = 0; i < n - 1; i++) s.push((p[i + 1][1] - p[i][1]) / (p[i + 1][0] - p[i][0]));
  for (let i = 0; i < n; i++) { const a = s[i - 1] ?? s[i] ?? 0, b = s[i] ?? s[i - 1] ?? 0; m.push(a * b <= 0 ? 0 : (2 * a * b) / (a + b)); }
  let d = first + f(p[0][0]) + " " + f(p[0][1]);
  for (let i = 0; i < n - 1; i++) { const t = (p[i + 1][0] - p[i][0]) / 3; d += "C" + [p[i][0] + t, p[i][1] + t * m[i], p[i + 1][0] - t, p[i + 1][1] - t * m[i + 1], p[i + 1][0], p[i + 1][1]].map(f).join(" "); }
  return d;
}
const band = (up, low) => (up.length < 2 ? "" : curve(up) + curve([...low].reverse(), "L") + "Z");
const grad = (id, c, a = .85, b = .12) => `<linearGradient id="${id}" x2="0" y2="1"><stop style="stop-color:var(--${c})" stop-opacity="${a}"/><stop offset="1" style="stop-color:var(--${c})" stop-opacity="${b}"/></linearGradient>`;
const hours = (X, y, W) => { let o = ""; for (let h = 0; h <= 24; h += W < 560 ? 6 : 3) o += `<text x="${X(h * 4)}" y="${y}" text-anchor="${h === 24 ? "end" : h ? "middle" : "start"}">${String(h).padStart(2, 0)}:00</text>`; return o; };
const nowLine = (x, y0, y1) => `<path d="M${x} ${y0}V${y1}" stroke="var(--ink)" stroke-width="1.5"/><rect x="${x - 23}" y="${y0 - 20}" width="46" height="20" rx="10" fill="var(--ink)"/><text x="${x}" y="${y0 - 5.5}" text-anchor="middle" style="fill:var(--bg);font-weight:600">now</text>`;
const ticks = (top) => { const s = top > 12 ? 6 : top > 6 ? 4 : top > 3 ? 2 : 1, o = []; for (let v = 0; v <= top; v += s) o.push(v); return o; };

export class Charts {
  constructor(root) { this.root = root; this.timed = {}; }
  $(id) { return this.root.getElementById(id); }
  begin(id, H) { const s = this.$(id), W = s.clientWidth || 600; s.setAttribute("viewBox", `0 0 ${W} ${H}`); s.style.height = H + "px"; return [s, W]; }

  // d: the server's answer. day: -1, 0 or 1. now: hours with a fraction.
  draw(d, day, now) {
    this.small = this.$("a").clientWidth < 640; this.day = day; this.at = now * 4; this.D = model(d.days[day + 1]);
    this.balance(); this.against({ id: "b", color: "sun", real: (r) => r.pv, fc: (r) => r.fc, word: "made" }, d.miss);
    this.against({ id: "u", color: "use", real: (r) => r.load, fc: (r) => r.hfc, word: "used", note: "The forecast is the one from midnight." }, d.house_miss); this.battery(); this.energy(); this.peaks(d); this.heat(d.heat);
  }

  // One pointer shows the same quarter hour in all three time graphs
  hover(id, X, L, R, y0, y1, text) {
    const s = this.$(id), card = s.parentElement, pop = card.querySelector(".pop"), g = document.createElementNS("http://www.w3.org/2000/svg", "g"); s.append(g);
    this.timed[id] = (i, own) => {
      const t = i == null ? null : text(i); if (!t) { g.innerHTML = ""; pop.style.display = "none"; return; }
      g.innerHTML = `<path d="M${X(i + .5)} ${y0}V${y1}" stroke="var(--soft)"/>` + t[1].map(([y, c]) => `<circle cx="${X(i + .5)}" cy="${y}" r="5" fill="var(--${c})" stroke="var(--card)" stroke-width="2"/>`).join("");
      if (!own) { pop.style.display = "none"; return; }
      pop.innerHTML = t[0]; pop.style.display = "block";
      const a = s.getBoundingClientRect(), b = card.getBoundingClientRect(), left = a.left - b.left + X(i + .5), w = pop.offsetWidth;
      pop.style.left = (left + w + 24 > card.clientWidth ? Math.max(6, left - w - 14) : left + 14) + "px"; pop.style.top = a.top - b.top + y0 + 6 + "px";
    };
    s.onpointermove = s.onpointerdown = (e) => { const r = s.getBoundingClientRect(), i = Math.floor(((e.clientX - r.left - L) / (r.width - L - R)) * N); for (const [n, f] of Object.entries(this.timed)) f(i >= 0 && i < N ? i : null, n === id); };
    s.onpointerleave = () => Object.values(this.timed).forEach((f) => f(null));
  }

  balance() {
    const { D, small } = this, H = small ? 330 : 400, [s, W] = this.begin("a", H), L = 34, R = 8, T = 24, B = H - 28, X = (i) => L + (i / N) * (W - L - R);
    const has = D.filter((r) => r.has), top = Math.max(2, ...has.map((r) => r.pv + r.give + r.grid)) * 1.08, low = Math.max(2, ...has.map((r) => r.load + r.store + r.sell)) * 1.08;
    const Z = T + ((B - T) * top) / (top + low), Y = (v) => Z - (v / (top + low)) * (B - T);
    let o = `<defs>${grad("ga", "sun", .95, .55)}${grad("gb", "grid", .9, .55)}${grad("gc", "bat", .95, .6)}${grad("gd", "use", .55, .85)}${grad("ge", "bat", .5, .9)}</defs>`;
    for (const [t, q] of [[top, 1], [low, -1]]) for (const v of ticks(t)) if (v || q > 0) o += `<path d="M${L} ${Y(v * q)}H${W - R}" stroke="var(--${v ? "line" : "ink"})" stroke-width="${v ? 1 : 1.5}"/><text x="${L - 7}" y="${Y(v * q) + 4}" text-anchor="end">${v}</text>`;
    const parts = [...runs(D, (r) => r.has && r.real).map((x) => [...x, 1]), ...runs(D, (r) => r.has && r.p).map((x) => [...x, .36])];
    for (const [a, b, op] of parts) for (const [keys, q, fill] of [[["pv", "give", "grid"], 1, ["ga", "gc", "gb"]], [["load", "store", "sell"], -1, ["gd", "ge", "gb"]]]) {
      const ids = slots(a, b), xs = wide(X, a, b), e = (l) => [l[0], ...l, l.at(-1)]; let base = ids.map(() => 0);
      keys.forEach((key, n) => { const next = base.map((v, i) => v + D[ids[i]][key]), P = (l) => e(l).map((v, i) => [xs[i], Y(q * v)]); o += `<path d="${band(P(next), P(base))}" fill="url(#${fill[n]})" opacity="${op}" stroke="var(--card)"/>`; base = next; });
    }
    if (!has.length) o += `<text x="${W / 2}" y="${Z - 12}" text-anchor="middle">Nothing measured on this day.</text>`;
    o += hours(X, H - 6, W); if (!this.day) o += nowLine(X(this.at), T - 2, B); s.innerHTML = o;
    const line = (c, n, v) => (v > .05 ? row(c, n, k(v) + " kW") : "");
    this.hover("a", X, L, R, T, B, (i) => { const r = D[i]; return r.has && [`<b>${clock(i)}</b>${r.p ? " our plan, simulated" : ""}${line("sun", "Sun", r.pv)}${line("grid", "From the grid", r.grid)}${line("bat", "From the battery", r.give)}${line("use", "House", r.load)}${line("bat", "Into the battery", r.store)}${line("grid", "Sold", r.sell)}`, []]; });
  }

  // Forecast beside real, once for the sun and once for the house. `c`: letter of the graph, colour, both values, words.
  against(c, miss) {
    const { D } = this, { id, color, real, fc } = c, H = 260, [s, W] = this.begin(id, H), L = 28, R = 6, T = 24, B = H - 28, X = (i) => L + (i / N) * (W - L - R);
    const m = miss ?? 0, top = Math.max(1, ...D.map((r) => Math.max(r.real ? real(r) : 0, (fc(r) || 0) * (1 + m)))) * 1.08, Y = (v) => B - (v / top) * (B - T);
    let o = `<defs>${grad("g" + id + "s", color, .95, .2)}</defs>`;
    for (const v of ticks(top)) o += `<path d="M${L} ${Y(v)}H${W - R}" stroke="var(--line)"/><text x="${L - 7}" y="${Y(v) + 4}" text-anchor="end">${v}</text>`;
    const P = (a, b, f) => { const l = slots(a, b).map((i) => Y(f(D[i]))), xs = wide(X, a, b); return [l[0], ...l, l.at(-1)].map((y, i) => [xs[i], y]); }, known = runs(D, (r) => fc(r) != null);
    if (miss != null) for (const [a, b] of known) o += `<path d="${band(P(a, b, (r) => fc(r) * (1 + m)), P(a, b, (r) => fc(r) * (1 - m)))}" fill="var(--ink)" opacity=".12"/>`;
    for (const [a, b] of runs(D, (r) => r.real)) { const p = P(a, b, real); o += `<path d="${band(p, p.map(([x]) => [x, B]))}" fill="url(#g${id}s)"/><path d="${curve(p)}" fill="none" stroke="var(--${color})" stroke-width="2.5"/>`; }
    for (const [a, b] of known) o += `<path d="${curve(P(a, b, fc))}" fill="none" stroke="var(--ink)" stroke-width="2" stroke-dasharray="6 5"/>`;
    o += hours(X, H - 6, W); if (!this.day) o += nowLine(X(this.at), T - 2, B); s.innerHTML = o;
    const both = D.filter((r) => r.real && fc(r) != null), made = sum(D, (r) => r.real && real(r));
    this.$(id + "t").textContent = this.day > 0 ? `${k(sum(D, fc))} kWh expected.` : both.length ? `${k(sum(both, real))} kWh ${c.word}, ${k(sum(both, fc))} kWh expected ${this.day ? "in the same hours" : "until now"}.` : `${k(made)} kWh ${c.word}. No forecast was saved for these hours.`;
    this.$(id + "m").hidden = miss == null; this.$(id + "n").textContent = miss == null ? "The usual miss is shown when there are three full days to learn from." : `Usual miss for a whole day: ${k(m * 100, 0)} %.`;
    if (c.note && this.day < 1) this.$(id + "n").textContent += ` ${c.note}`;
    this.hover(id, X, L, R, T, B, (i) => { const r = D[i]; if (fc(r) == null && !r.real) return null; return [`<b>${clock(i)}</b>${r.real ? row(color, "Real", k(real(r)) + " kW") : ""}${fc(r) != null ? row("ink", "Forecast", k(fc(r)) + " kW") : ""}`, [...(r.real ? [[Y(real(r)), color]] : []), ...(fc(r) != null ? [[Y(fc(r)), "ink"]] : [])]]; });
  }

  battery() {
    const { D } = this, H = 260, [s, W] = this.begin("c", H), L = 32, R = 6, T = 24, B = H - 28, X = (i) => L + (i / N) * (W - L - R), Y = (v) => B - (v / 100) * (B - T);
    let o = `<defs>${grad("gt", "bat", .7, .08)}</defs>`, a = 0;
    for (let i = 1; i <= N; i++) if (i === N || D[i].price !== D[a].price) {
      const p = D[a].price, w = X(i) - X(a); if (p != null) o += `<rect x="${X(a) + 1}" y="${T}" width="${Math.max(1, w - 2)}" height="${B - T}" rx="5" fill="var(--p${level(D, p)})"/>${w > 20 ? `<text x="${X(a) + w / 2}" y="${B - 8}" text-anchor="middle" style="fill:var(--ink)">${k(p, w > 36 ? 1 : 0)}</text>` : ""}`; a = i;
    }
    for (const v of [0, 50, 100]) o += `<path d="M${L} ${Y(v)}H${W - R}" stroke="var(--ink)" opacity=".13"/><text x="${L - 6}" y="${Y(v) + 4}" text-anchor="end">${v}</text>`;
    const P = (x, y, key) => { const l = slots(x, y).map((i) => Y(D[i][key])), xs = wide(X, x, y); return [l[0], ...l, l.at(-1)].map((v, i) => [xs[i], v]); };
    for (const [x, y] of runs(D, (r) => r.soc != null)) { const p = P(x, y, "soc"); o += `<path d="${band(p, p.map(([q]) => [q, B]))}" fill="url(#gt)"/><path d="${curve(p)}" fill="none" stroke="var(--bat)" stroke-width="3"/>`; }
    for (const [x, y] of runs(D, (r) => r.sim != null)) o += `<path d="${curve(P(x, y, "sim"))}" fill="none" stroke="var(--ink)" stroke-width="2" stroke-dasharray="6 5"/>`;
    o += hours(X, H - 6, W); if (!this.day) o += nowLine(X(this.at), T - 2, B); s.innerHTML = o;
    const q = this.day ? null : D[Math.floor(this.at)]; this.$("cn").textContent = `Our battery is simulated and has run on its own since the test began, so its level is not the real one.${q?.soc != null && q.sim != null ? ` Now about ${k(q.soc, 0)} % real and ${k(q.sim, 0)} % simulated.` : ""}`;
    this.hover("c", X, L, R, T, B, (i) => { const r = D[i]; if (r.price == null) return null; return [`<b>${clock(i)}</b>${r.soc != null ? row("bat", "Battery", k(r.soc, 0) + " %") : ""}${r.sim != null ? row("ink", "Our plan", k(r.sim, 0) + " %") : ""}${row("", "Price", k(r.price) + " c")}`, [...(r.soc != null ? [[Y(r.soc), "bat"]] : []), ...(r.sim != null ? [[Y(r.sim), "ink"]] : [])]]; });
  }

  energy() { // the sun first runs the house, then fills the battery, then is sold; the battery and the grid give the rest
    const { D, day } = this, use = D.filter((r) => r.has && (day > 0 ? r.p : r.real)), F = {};
    for (const r of use) {
      const from = { Sun: r.pv, "From battery": r.give, Grid: r.grid }, to = { House: r.load, "Into battery": r.store, Sold: r.sell };
      for (const t of [...Object.keys(to), "Losses"]) for (const f of Object.keys(from)) { const v = t === "Losses" ? from[f] : Math.min(from[f], to[t]); from[f] -= v; if (t !== "Losses") to[t] -= v; F[f + ">" + t] = (F[f + ">" + t] || 0) + v / 4; }
    }
    this.$("dt").textContent = [`${use.length < 92 ? `${k(use.length / 4)} measured hours of yesterday` : "Yesterday"}, in kWh.`, `Today, ${k(use.length / 4)} measured hours, in kWh.`, `Tomorrow, the first ${k(use.length / 4)} hours, in kWh. Our plan, simulated.`][day + 1];
    const color = { Sun: "sun", Grid: "grid", "From battery": "bat", House: "use", "Into battery": "bat", Sold: "grid", Losses: "line" }, get = (f, t) => F[f + ">" + t] || 0;
    const tos = ["House", "Into battery", "Sold", "Losses"], froms = ["Sun", "Grid", "From battery"], left = froms.map((f) => [f, tos.reduce((a, t) => a + get(f, t), 0)]).filter((x) => x[1] > .05), right = tos.map((t) => [t, froms.reduce((a, f) => a + get(f, t), 0)]).filter((x) => x[1] > .05);
    const H = 330, [s, W] = this.begin("d", H), total = right.reduce((a, x) => a + x[1], 0); if (!total) { s.innerHTML = `<text x="${W / 2}" y="${H / 2}" text-anchor="middle">Nothing measured yet.</text>`; return; }
    const gap = 40, scale = (H - 50 - gap * (Math.max(left.length, right.length) - 1)) / total, x0 = W < 460 ? 90 : 104, x1 = W - (W < 460 ? 92 : 112), pos = {}; let o = "<defs>", links = "";
    const stack = (list, x, side) => { let y = (H - list.reduce((a, n) => a + n[1] * scale, 0) - gap * (list.length - 1)) / 2 - 6; return list.map(([n, v]) => { pos[n] = y; const h = Math.max(2, v * scale), at = `x="${side ? x + 22 : x - 10}" text-anchor="${side ? "start" : "end"}"`, t = `<rect x="${x}" y="${y}" width="12" height="${h}" rx="${Math.min(4, h / 2)}" fill="var(--${n === "Losses" ? "soft" : color[n]})"/><text class="n" ${at} y="${y + h / 2}">${k(v)}</text><text ${at} y="${y + h / 2 + 17}">${n}</text>`; y += v * scale + gap; return t; }).join(""); };
    const nodes = stack(left, x0, 0) + stack(right, x1, 1);
    left.forEach(([f], a) => right.forEach(([t], b) => {
      const v = get(f, t); if (v < .05) return; const w = v * scale, y0 = pos[f], y1 = pos[t], xa = x0 + 12, m = (xa + x1) / 2, id = `k${a}${b}`; pos[f] += w; pos[t] += w;
      o += `<linearGradient id="${id}"><stop style="stop-color:var(--${color[f]})"/><stop offset="1" style="stop-color:var(--${t === "Losses" ? "soft" : color[t]})"/></linearGradient>`;
      links += `<path d="M${xa} ${y0}C${m} ${y0} ${m} ${y1} ${x1} ${y1}V${y1 + w}C${m} ${y1 + w} ${m} ${y0 + w} ${xa} ${y0 + w}Z" fill="url(#${id})" opacity=".45"><title>${f} to ${t}: ${k(v)} kWh</title></path>`;
      if (w > 17) links += `<text x="${xa + (x1 - xa) * .2}" y="${y0 + (y1 - y0) * .104 + w / 2 + 4}" text-anchor="middle" style="fill:var(--ink)">${k(v)}</text>`;
    }));
    s.innerHTML = o + "</defs>" + links + nodes;
  }

  peaks(d) {
    const card = this.$("p").parentElement; card.hidden = !d.power; if (!d.power) return;
    const rows = d.power.blocks, G = 80, H = 24 + rows.length * G + 20, [s, W] = this.begin("p", H), L = 62, R = 66, lim = d.limit / 1000, top = Math.max(lim, ...rows.map((b) => Math.max(b.real || 0, b.sim || 0) / 1000)) * 1.12, X = (v) => L + (v / top) * (W - L - R);
    const two = (h) => String(h).padStart(2, 0), spans = (l) => l.map(([a, b]) => (b - a === 24 ? "all day" : `${two(a)}–${two(b)}`)).join(", ");
    const when = (n) => { const t = d.blocks.times[n]; return [t.workday.length && `workdays ${spans(t.workday)}`, t.off.length && `days off ${spans(t.off)}`].filter(Boolean); };
    const empty = (n) => { const t = d.blocks.next[n]; return t ? `next: ${dayName(t.slice(0, 10), { weekday: "short", day: "numeric", month: "short" })}, ${t.slice(11, 16)}` : "no such hours left this month"; };
    let o = `<defs><linearGradient id="gp"><stop style="stop-color:var(--grid)" stop-opacity=".45"/><stop offset="1" style="stop-color:var(--grid)"/></linearGradient></defs>`;
    rows.forEach((b, i) => {
      const y = 22 + i * G, a = b.real == null ? null : b.real / 1000, lines = when(b.block).concat(a == null ? empty(b.block) : []);
      o += `<text x="0" y="${y + 17}" style="fill:var(--ink)">Block ${b.block}</text><rect x="${L}" y="${y}" width="${W - L - R}" height="24" rx="7" fill="var(--ink)" opacity=".07"/>${a ? `<rect x="${L}" y="${y}" width="${X(a) - L}" height="24" rx="7" fill="url(#gp)"/>` : ""}${b.sim != null ? `<path d="M${X(b.sim / 1000)} ${y - 4}v32" stroke="var(--ink)" stroke-width="3" stroke-linecap="round"/>` : ""}`
        + `<text class="n" x="${W}" y="${y + 17}" text-anchor="end">${a == null ? "none yet" : k(a) + " kW"}</text>` + lines.map((t, n) => `<text x="${L}" y="${y + 41 + n * 16}">${t}</text>`).join("");
    });
    s.innerHTML = o + `<path d="${rows.map((_, i) => `M${X(lim)} ${18 + i * G}v32`).join("")}" stroke="var(--limit)" stroke-width="2"/><text x="${X(lim)}" y="${H - 8}" text-anchor="middle" style="fill:var(--limit)">limit today ${k(lim)} kW</text>`;
    const list = rows.map((b) => b.block), none = [1, 2, 3, 4, 5].filter((b) => !list.includes(b)), and = (l) => (l.length > 1 ? l.slice(0, -1).join(", ") + " and " : "") + l.at(-1);
    this.$("ps").textContent = `${d.blocks.winter ? "Winter (November to February)" : "Summer (March to October)"} has blocks ${and(list)}. Block${none.length > 1 ? "s" : ""} ${and(none)} ${none.length > 1 ? "are" : "is"} not used now. Days off are weekends and public holidays.`;
    this.$("pt").textContent = `${dayName(d.power.month + "-15", { month: "long", year: "numeric" })}. One bar for each time block of the network, highest 15 minutes.${d.power.since?.slice(0, 7) === d.power.month ? ` Counted since ${dayName(d.power.since.slice(0, 10), { day: "numeric", month: "long" })}, so earlier peaks are missing.` : ""}`;
  }

  heat(days) {
    const { small } = this, c = small ? 17 : 21, H = days.length * c + 52, [s, W] = this.begin("h", H), L = 52, cw = (W - L) / 48, top = Math.max(3, Math.ceil(Math.max(0, ...days.flatMap((d) => d.values)) / 1000)); let o = "";
    this.$("ht").textContent = `House use, last ${days.length} days`;
    days.forEach((d, n) => {
      if (!small || n % 2 === 0) o += `<text x="${L - 8}" y="${n * c + c * .72}" text-anchor="end">${dayName(d.day)}</text>`;
      d.values.forEach((v, i) => { o += `<rect x="${(L + i * cw + .75).toFixed(1)}" y="${n * c + .75}" width="${(cw - 1.5).toFixed(1)}" height="${c - 1.5}" rx="3" fill="var(--grid)" fill-opacity="${v == null ? 0 : (.05 + .95 * Math.min(1, v / 1000 / top)).toFixed(2)}"><title>${dayName(d.day)} ${clock(i * 2)}: ${v == null ? "not measured" : k(v / 1000) + " kW"}</title></rect>`; });
    });
    for (let h = 0; h <= 24; h += small ? 6 : 3) o += `<text x="${L + h * 2 * cw}" y="${days.length * c + 18}" text-anchor="${h === 24 ? "end" : h ? "middle" : "start"}">${String(h).padStart(2, 0)}:00</text>`;
    s.innerHTML = o + `<text x="${L}" y="${H - 6}">0 kW</text>` + [0, .2, .4, .6, .8, 1].map((v, i) => `<rect x="${L + 38 + i * 24}" y="${H - 17}" width="22" height="12" rx="3" fill="var(--grid)" fill-opacity="${.05 + v * .95}"/>`).join("") + `<text x="${L + 190}" y="${H - 6}">${top} kW</text>`;
  }
}
const row = (c, name, v) => `<br>${c ? `<i style="background:var(--${c})"></i>` : ""}${name} <b>${v}</b>`;
