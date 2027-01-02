// Compare page: what other suppliers would cost, and the plan with their prices. It only shows; suppliers are entered on the page Prices.
import { CSS, MONTH, chart, clock, dayName, el, legend, ms, num, planParts, row, sv } from "./plan.js";

// One colour for each supplier, always in this order, so a colour never moves to another supplier
const LIGHT = ["#257de0", "#f47230", "#00b894", "#f2a600", "#ee7fac", "#008a17", "#6a4ce2", "#ec4647"];
const DARK = ["#338ced", "#e76624", "#00a888", "#d28e05", "#e24d8b", "#0aac23", "#9887ef", "#eb6263"];
const vars = (list) => list.map((c, i) => `--s${i + 1}:${c}`).join(";");
const OWN = "Your supplier";
const MORE = `:host{--s0:#191919;${vars(LIGHT)}}@media(prefers-color-scheme:dark){:host{--s0:#efefef;${vars(DARK)}}}
a.go,button{font:inherit;color:inherit;background:none;border:1px solid var(--line);border-radius:22px;min-height:44px;padding:0 16px;cursor:pointer;display:inline-flex;align-items:center;gap:8px;text-decoration:none}
a.go:focus-visible,button:focus-visible,summary:focus-visible{outline:3px solid var(--ours);outline-offset:2px}
button[aria-pressed=true]{border-color:var(--ink);box-shadow:inset 0 0 0 1px var(--ink);font-weight:600}
.who{display:flex;gap:8px;flex-wrap:wrap;margin:14px 0 0}.dot{width:12px;height:12px;border-radius:50%;flex:none;display:inline-block}
.bars{display:grid;grid-template-columns:minmax(90px,max-content) 1fr;gap:10px 14px;align-items:center}
.bars>span{overflow-wrap:anywhere}.track{display:flex;align-items:center;gap:8px;min-height:24px}.bar{height:20px;border-radius:0 4px 4px 0;flex:none;min-width:2px}
.track b{font-variant-numeric:tabular-nums}.track small{color:var(--muted);font-size:13px}
.note p+p,.note ul+p{margin-top:8px}.note ul{margin:4px 0 0;padding-left:20px}
summary{cursor:pointer;min-height:44px;display:flex;align-items:center;font-weight:600}summary::before{content:"▸";margin-right:8px}details[open] summary::before{content:"▾"}
details section{border:0;padding:0;margin:0}td.sum{font-weight:600}td:first-child .dot{margin-right:8px}
td.sum,td:nth-child(4){white-space:nowrap}
@media(max-width:600px){.track small{display:none}svg.own text{font-size:12px}}`;
const size = () => (window.innerWidth < 600 ? { width: 340, height: 190 } : {}); // a phone gets its own drawing, so the letters stay readable
const eur = (v) => `${v < 0 ? "−" : ""}€ ${Math.abs(v).toFixed(2)}`, signed = (v) => `${v > 0 ? "+" : v < 0 ? "−" : ""}€ ${Math.abs(v).toFixed(2)}`;
const dot = (i) => el("span", { class: "dot", style: `background:var(--s${i})` });
const title = (x) => x.name || OWN;
const list = (words) => (words.length > 1 ? `${words.slice(0, -1).join(", ")} and ${words.at(-1)}` : words[0]);

// Lines around zero, one point for each day
function course(lines, colors) {
  const small = window.innerWidth < 600, W = small ? 340 : 1000, H = small ? 210 : 300, L = small ? 46 : 56, R = small ? 10 : 170, T = 14, B = 28;
  const days = [...new Set(lines.flatMap((l) => l.points.map((p) => p[0])))].sort();
  const values = lines.flatMap((l) => l.points.map((p) => p[1])), lo = Math.min(0, ...values), hi = Math.max(0, ...values);
  const step = [0.1, 0.2, 0.5, 1, 2, 5, 10, 20, 50, 100, 200, 500, 1000].find((s) => (hi - lo) / s <= 5) ?? 2000;
  const a = Math.floor(lo / step) * step, z = Math.max(Math.ceil(hi / step) * step, a + step);
  const t = (d) => Date.parse(d), t0 = t(days[0]) - 864e5, t1 = t(days.at(-1)); // every line begins at 0, before the first day
  const x = (v) => L + ((v - t0) / (t1 - t0)) * (W - L - R), y = (v) => T + ((z - v) / (z - a)) * (H - T - B);
  const svg = sv("svg", { viewBox: `0 0 ${W} ${H}`, class: "own", role: "img", "aria-label": "Difference to your supplier, added up day after day" });
  for (let v = a; v <= z + step / 2; v += step) {
    const zero = Math.abs(v) < step / 2;
    svg.append(sv("line", { x1: L, x2: W - R, y1: y(v), y2: y(v), style: `stroke:var(--${zero ? "ink" : "line"})` }), sv("text", { x: L - 8, y: y(v) + 4, "text-anchor": "end" }, zero ? "0" : `${v > 0 ? "+" : "−"}${Math.abs(v).toFixed(step < 1 ? 1 : 0)} €`));
  }
  let last = -1e9;
  for (const d of days) if (x(t(d)) - last > (small ? 64 : 110) && x(t(d)) < W - R - 20 || d === days[0]) { last = x(t(d)); svg.append(sv("text", { x: last, y: H - 8, "text-anchor": "middle" }, dayName(d).replace(/^\w+,? /, ""))); }
  const ends = [{ y: y(0), name: OWN }];
  for (const l of lines) {
    if (!l.points.length) continue;
    const c = colors[l.name], pts = [[new Date(t(l.points[0][0]) - 864e5).toISOString().slice(0, 10), 0], ...l.points], end = l.points.at(-1);
    svg.append(sv("path", { d: pts.map((p, i) => `${i ? "L" : "M"}${x(t(p[0])).toFixed(1)} ${y(p[1]).toFixed(1)}`).join(""), style: `fill:none;stroke:var(--s${c});stroke-width:2;stroke-linejoin:round` }),
      sv("circle", { cx: x(t(end[0])), cy: y(end[1]), r: 4, style: `fill:var(--s${c});stroke:var(--card);stroke-width:2` }));
    ends.push({ y: y(end[1]), name: l.name });
  }
  if (!small) { // names at the end of the lines, moved apart where they would cover each other
    ends.sort((p, q) => p.y - q.y);
    for (let i = 1; i < ends.length; i++) ends[i].y = Math.max(ends[i].y, ends[i - 1].y + 15);
    const over = ends.at(-1).y - (H - B); if (over > 0) for (let i = ends.length - 1, top = H - B; i >= 0 && ends[i].y > top; i--, top -= 15) ends[i].y = top;
    for (const e of ends) svg.append(sv("text", { x: W - R + 12, y: e.y + 4, style: "fill:var(--ink)" }, e.name.length > 22 ? e.name.slice(0, 21) + "…" : e.name));
  }
  const cross = sv("line", { y1: T, y2: H - B, style: "stroke:var(--muted);display:none" }), tip = el("div", { class: "tip" }); svg.append(cross);
  svg.addEventListener("pointermove", (e) => {
    const r = svg.getBoundingClientRect(), at = t0 + ((((e.clientX - r.left) / r.width) * W - L) / (W - L - R)) * (t1 - t0);
    const day = days.reduce((p, q) => (Math.abs(t(q) - at) < Math.abs(t(p) - at) ? q : p));
    tip.replaceChildren(el("div", {}, `Up to ${dayName(day)}`), ...lines.flatMap((l) => { const p = l.points.find((q) => q[0] === day); return p ? [el("div", {}, el("span", { class: "key", style: `border-color:var(--s${colors[l.name]})` }), el("b", {}, signed(p[1])), ` ${l.name}`)] : []; }));
    cross.setAttribute("x1", x(t(day))); cross.setAttribute("x2", x(t(day))); cross.style.display = tip.style.display = "block";
    const px = (x(t(day)) / W) * r.width, right = px > r.width / 2;
    tip.style.left = right ? "auto" : px + 10 + "px"; tip.style.right = right ? r.width - px + 10 + "px" : "auto";
  });
  svg.addEventListener("pointerleave", () => (cross.style.display = tip.style.display = "none"));
  return el("div", { class: "chart" }, svg, tip);
}

function bars(ready, colors) {
  const top = Math.max(0.01, ...ready.map((x) => Math.abs(x.coming.total))), best = ready.reduce((a, b) => (b.coming.total < a.coming.total ? b : a));
  return el("div", { class: "bars" }, ready.flatMap((x) => { const c = x.coming;
    return [el("span", {}, title(x)), el("div", { class: "track" }, el("span", { class: "bar", style: `width:${Math.max(0, c.total / top) * 45}%;background:var(--s${colors[x.name]})` }),
      el("b", {}, eur(c.total)), ...(x === best && ready.length > 1 ? [el("span", {}, "lowest")] : []), el("small", {}, `buys ${num(c.bought_kwh)} kWh, sells ${num(c.sold_kwh)} kWh`))]; }));
}

function prices(chosen, own, color) {
  const plan = chosen.coming.plan, times = plan.map((s) => [ms(s.start), s.start]), both = own && own !== chosen;
  // A price holds for its whole quarter hour, so the line has steps
  const line = (x) => x.coming.plan.flatMap((s) => [[ms(s.start), s.price], [ms(s.start) + 899999, s.price]]);
  const series = [...(both ? [{ name: OWN, color: "s0", dash: true, points: line(own) }] : []), { name: title(chosen), color, points: line(chosen) }];
  const top = Math.max(...series.flatMap((s) => s.points.map((p) => p[1]))), step = top > 60 ? 20 : top > 24 ? 10 : 5, max = Math.ceil(top / step) * step;
  return el("section", {}, el("h2", {}, "Price for one kWh from the grid"), el("p", {}, "Energy, network energy and VAT, in cents."),
    both ? legend(series.map((s) => [s.color, s.name, s.dash])) : [],
    chart({ ...size(), label: "Price for one kWh from the grid", max, ticks: Array.from({ length: max / step + 1 }, (_, i) => i * step), format: (v) => `${num(v, 0)} c`, times, series }));
}

function grid(chosen, color) {
  const plan = chosen.coming.plan, top = Math.max(2000, ...plan.map((s) => s.grid_w)), max = Math.ceil(top / 2000) * 2000;
  return el("section", {}, el("h2", {}, "Planned power from the grid"), chart({
    ...size(), label: "Planned power from the grid", max, ticks: Array.from({ length: max / 2000 + 1 }, (_, i) => i * 2000), format: (v) => `${num(v / 1000)} kW`,
    times: plan.map((s) => [ms(s.start), s.start]), series: [{ name: "from the grid", color, points: plan.map((s) => [ms(s.start), Math.max(0, s.grid_w)]) }],
  }));
}

function months(d, colors) {
  const head = row(["", "Days", "Total", "Difference", "Energy", "Network", "Power", "Fee", "Sold"], "th");
  return d.months.map((m) => el("div", { class: "scroll" }, el("h2", { style: "margin-top:16px" }, MONTH(m.month)), el("table", {}, head.cloneNode(true), m.rows.map((r) => {
    const tr = row(["", r.days, eur(r.total), r.name ? signed(r.difference) : "", ...["energy", "network", "power", "fee"].map((k) => num(r[k], 2)), r.sold ? `−${num(r.sold, 2)}` : "0.00"]);
    tr.children[0].append(dot(colors[r.name]), r.name || OWN); tr.children[2].className = "sum"; return tr;
  }))));
}

export function render(root, d, state) {
  const all = d.suppliers, others = all.slice(1), colors = Object.fromEntries(all.map((x, i) => [x.name, i]));
  const wrap = el("div", { class: "wrap" }), link = (text) => { const a = el("a", { class: "go", href: "/evenpeak/prices" }, text); a.onclick = (e) => { if (e.ctrlKey || e.metaKey || e.shiftKey) return; e.preventDefault(); e.stopPropagation(); history.pushState(null, "", "/evenpeak/prices"); window.dispatchEvent(new CustomEvent("location-changed", { detail: { replace: false } })); }; return a; };
  root.replaceChildren(el("style", {}, CSS + MORE), wrap);
  wrap.append(el("h1", {}, "Compare suppliers"));
  if (!others.length) {
    wrap.append(el("section", {}, el("h2", {}, "No other supplier is entered yet"), el("p", {}, "Enter the prices of another supplier. Evenpeak then shows its plan for the coming day, and what your last days would have cost there."),
      d.admin ? link("Enter a supplier") : el("p", {}, "An administrator of Home Assistant can do it.")));
    return;
  }
  wrap.append(el("p", {}, "Your house use and sun, with the prices of each supplier. Each one has its own plan. The battery follows none of them."), d.admin ? link("Change prices and suppliers") : []);

  const wrong = [...others.filter((x) => x.missing.length).map((x) => `${x.name}: ${list(x.missing)} missing`), ...others.filter((x) => x.no_prices).map((x) => `${x.name}: its sensor gives no prices`)];
  if (wrong.length || !all[0].fee) wrap.append(el("section", { class: "note" }, el("p", {}, wrong.length ? "This comparison is not complete:" : "Your own monthly fee is 0."),
    wrong.length ? el("ul", {}, [...wrong, ...(all[0].fee ? [] : [`${OWN}: the monthly fee is 0`])].map((t) => el("li", {}, t))) : [],
    el("p", {}, wrong.length ? "A missing value counts as 0. So a missing fee makes that supplier look too cheap, and a missing export price makes it look too dear." : "If you pay one, enter it on the page Prices, or the other suppliers look too dear.")));

  const ready = all.filter((x) => x.coming);
  if (ready.length) {
    const from = ready[0].coming.plan[0].start, waiting = all.length - ready.length;
    wrap.append(el("section", {}, el("h2", {}, "Cost of the next 24 hours"), el("p", {}, `Forecast from ${dayName(from)} ${clock(from)}, made new each hour. All begin with the same battery level.`), bars(ready, colors),
      el("p", { style: "margin-top:12px" }, `With VAT, network, monthly fee, sold energy, and the energy left in the battery.${waiting ? ` ${waiting} more ${waiting === 1 ? "plan is" : "plans are"} being calculated.` : ""}`)));
    const chosen = ready.find((x) => x.name === state.name) ?? ready[1] ?? ready[0], color = `s${colors[chosen.name]}`;
    wrap.append(el("h1", { style: "margin-top:26px" }, "The plan with each supplier"), el("div", { class: "who", role: "group", "aria-label": "Supplier" }, ready.map((x) => {
      const b = el("button", { "aria-pressed": String(x === chosen) }, dot(colors[x.name]), title(x)); b.onclick = () => { state.name = x.name; render(root, d, state); [...root.querySelectorAll(".who button")].find((e) => e.getAttribute("aria-pressed") === "true").focus(); }; return b;
    })));
    const until = chosen.known_until, plan = chosen.coming.plan;
    if (chosen.market && until && until < plan.at(-1).start.slice(0, 16)) wrap.append(el("section", { class: "note" }, el("p", {}, `The market prices are known until ${dayName(until)} ${clock(until)}. After that the plan uses the prices of the day before.`)));
    const [graph, table] = planParts(plan, size()), more = el("details", state.open ? { open: "" } : {}, el("summary", {}, "The plan as a table, with reasons"), table);
    more.ontoggle = () => (state.open = more.open);
    wrap.append(prices(chosen, ready.find((x) => !x.name), color), graph, grid(chosen, color), el("section", {}, more));
  } else wrap.append(el("section", {}, el("p", {}, "The plans for the coming day are being calculated. One is ready each minute.")));

  const lines = d.course.filter((l) => l.points.length), so = el("section", {}, el("h2", {}, "Your real days so far"));
  if (lines.length) so.append(el("p", {}, "The difference to your supplier, added up day after day. Below 0 is cheaper than yours."),
    el("div", { class: "legend" }, lines.map((l) => el("span", {}, el("span", { class: "key", style: `border-color:var(--s${colors[l.name]})` }), l.name))), course(lines, colors), ...months(d, colors));
  so.append(el("p", { style: "margin-top:12px" }, `${d.busy ? "Still calculating: one day of one supplier every two minutes. " : lines.length ? "" : "No finished day is calculated yet. "}EUR with VAT. Each finished day is calculated again with your real house use and sun. Power charge and fee are counted for the days shown, and each supplier is compared on the days it has. A month in winter says little about the summer.`));
  wrap.append(so);
}

if (!customElements.get("evenpeak-compare")) customElements.define("evenpeak-compare", class extends HTMLElement {
  set hass(h) { this._hass = h; if (!this._timer && this.isConnected) this._start(); }
  connectedCallback() { if (this._hass) this._start(); }
  disconnectedCallback() { clearInterval(this._timer); this._timer = null; }
  _start() {
    if (!this.shadowRoot) this.attachShadow({ mode: "open" });
    this._state ??= {}; clearInterval(this._timer); this._timer = setInterval(() => this._load(), 60000); this._load();
  }
  async _load() {
    try {
      const d = await this._hass.callApi("GET", "evenpeak/compare"), { now, ...rest } = d, seen = JSON.stringify(rest);
      if (seen === this._seen) return; // nothing new, so an open table or a graph under the finger stays
      this._seen = seen; render(this.shadowRoot, d, this._state);
    } catch (e) { if (!this._seen) this.shadowRoot.replaceChildren(el("p", {}, "The comparison could not be loaded. Is Evenpeak running?")); }
  }
});
