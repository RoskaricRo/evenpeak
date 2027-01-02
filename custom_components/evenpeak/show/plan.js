// Battery plan page. Used by the Home Assistant panel and by the log report.
export const CSS = `
:host,.bp{--bg:#f6f6f5;--card:#fff;--ink:#191919;--muted:#666;--line:#e3e3e1;--ours:#257de0;--real:#f47230;--cheap:#d7efe8;--mid:#efefef;--high:#fbdccb;--warn:#fbb315;
 display:block;background:var(--bg);color:var(--ink);font:15px/1.45 system-ui,sans-serif;min-height:100%}
@media(prefers-color-scheme:dark){:host,.bp{--bg:#111;--card:#191919;--ink:#efefef;--muted:#9c9c9c;--line:#333;--ours:#338ced;--real:#e76624;--cheap:#123b33;--mid:#2b2b2b;--high:#4d2917}}
.wrap{max-width:1080px;margin:0 auto;padding:16px}
h1{font-size:22px;margin:0 0 4px}h2{font-size:17px;margin:0 0 4px}p{margin:0 0 10px;color:var(--muted)}
section{background:var(--card);border:1px solid var(--line);border-radius:10px;padding:16px;margin:14px 0}
.note{border-left:4px solid var(--warn)}
.note p{color:var(--ink);margin:0}
table{border-collapse:collapse;width:100%;font-variant-numeric:tabular-nums}
th,td{padding:6px 8px;text-align:right;border-bottom:1px solid var(--line)}
th{color:var(--muted);font-weight:500}th:first-child,td:first-child,.l{text-align:left}
.scroll{overflow-x:auto}.cheap td.p{background:var(--cheap)}.mid td.p{background:var(--mid)}.high td.p{background:var(--high)}
.legend{display:flex;gap:18px;flex-wrap:wrap;color:var(--muted);font-size:13px;margin-bottom:4px}
.key{display:inline-block;width:18px;height:0;border-top:3px solid;vertical-align:middle;margin-right:6px}
.box{display:inline-block;width:12px;height:12px;border-radius:3px;vertical-align:-1px;margin-right:6px}
svg{display:block;width:100%;height:auto;touch-action:pan-y}svg text{fill:var(--muted);font-size:12px}
.chart{position:relative}.tip{position:absolute;top:4px;pointer-events:none;background:var(--card);border:1px solid var(--line);border-radius:6px;padding:6px 9px;font-size:13px;white-space:nowrap;display:none}
.tip b{font-variant-numeric:tabular-nums}
@media(max-width:600px){.wrap{padding:8px}section{padding:12px}svg text{font-size:20px}}
`;
const NS = "http://www.w3.org/2000/svg";
export const el = (tag, props = {}, ...kids) => {
  const n = document.createElement(tag);
  for (const [k, v] of Object.entries(props)) k === "class" ? (n.className = v) : n.setAttribute(k, v);
  for (const k of kids.flat()) n.append(k instanceof Node ? k : String(k));
  return n;
};
export const sv = (tag, props = {}, text) => {
  const n = document.createElementNS(NS, tag);
  for (const [k, v] of Object.entries(props)) n.setAttribute(k, v);
  if (text !== undefined) n.textContent = text;
  return n;
};
// Times carry the home's own offset. Show them as written, not in the browser's time zone.
export const clock = (iso) => iso.slice(11, 16);
export const dayName = (iso) => new Date(iso.slice(0, 10) + "T12:00:00Z").toLocaleDateString("en-GB", { weekday: "short", day: "numeric", month: "short", timeZone: "UTC" });
export const ms = (iso) => Date.parse(iso);
let steps = [17.5, 22]; // price colours: thirds between the lowest and the highest price in the plan
const level = (c) => (c < steps[0] ? "cheap" : c < steps[1] ? "mid" : "high");
const ACTION = { charge: "Charge from grid", hold: "Hold battery", use: "Normal use", sell: "Sell from the battery", sun: "Sell the sun" };

export function chart(opt) {
  const W = opt.width || 1000, H = opt.height || 240, L = 52, R = 12, T = 12, B = 26;
  const small = window.innerWidth < 600 && !opt.width; // larger letters there, so fewer of them
  const all = opt.series.flatMap((s) => s.points);
  if (!all.length) return el("p", {}, "No data yet.");
  const x0 = opt.from ?? Math.min(...all.map((p) => p[0])), x1 = opt.to ?? Math.max(...all.map((p) => p[0]));
  const x = (t) => L + ((t - x0) / (x1 - x0 || 1)) * (W - L - R), y = (v) => H - B - (v / opt.max) * (H - T - B);
  const svg = sv("svg", { viewBox: `0 0 ${W} ${H}`, role: "img", "aria-label": opt.label, ...(opt.width ? { class: "own" } : {}) });
  for (const b of opt.bands || []) {
    const a = Math.max(b.from, x0), z = Math.min(b.to, x1);
    if (z > a) svg.append(sv("rect", { x: x(a), y: T, width: x(z) - x(a), height: H - T - B, style: `fill:var(--${b.level})` }));
  }
  for (const v of opt.ticks) {
    svg.append(sv("line", { x1: L, x2: W - R, y1: y(v), y2: y(v), style: "stroke:var(--line)" }));
    svg.append(sv("text", { x: L - 6, y: y(v) + 4, "text-anchor": "end" }, small ? opt.format(v).replace(" kW", "") : opt.format(v)));
  }
  // Hour labels are taken from the data's own local times
  let lastLabel = -1e9, hourBefore = null;
  for (const [t, iso] of opt.times) {
    const hour = iso.slice(11, 13), fresh = hour !== hourBefore && (hourBefore !== null || iso.slice(14, 16) === "00");
    hourBefore = hour;
    if (t < x0 || t > x1 || !fresh || +hour % 6) continue;
    if (x(t) - lastLabel < (small ? 110 : 60) || x(t) > W - 45) continue;
    lastLabel = x(t);
    svg.append(sv("text", { x: x(t), y: H - 8, "text-anchor": "middle" }, hour === "00" ? dayName(iso) : `${hour}:00`));
  }
  for (const s of opt.series) {
    if (!s.points.length) continue;
    let d = "", prev = null;
    for (const p of s.points) {
      if (p[1] == null) { prev = null; continue; }
      d += `${prev !== null && p[0] - prev < 3.6e6 ? "L" : "M"}${x(p[0]).toFixed(1)} ${y(Math.min(opt.max, Math.max(0, p[1]))).toFixed(1)}`;
      prev = p[0];
    }
    svg.append(sv("path", { d, style: `fill:none;stroke:var(--${s.color});stroke-width:2;stroke-linejoin:round${s.dash ? ";stroke-dasharray:6 4" : ""}` }));
  }
  if (opt.now > x0 && opt.now < x1) {
    svg.append(sv("line", { x1: x(opt.now), x2: x(opt.now), y1: T, y2: H - B, style: "stroke:var(--muted);stroke-dasharray:2 4" }));
    svg.append(sv("text", { x: x(opt.now) + 5, y: T + 10 }, "now"));
  }
  const cross = sv("line", { y1: T, y2: H - B, style: "stroke:var(--muted);display:none" });
  svg.append(cross);
  const tip = el("div", { class: "tip" }), box = el("div", { class: "chart" }, svg, tip);
  svg.addEventListener("pointermove", (e) => {
    const r = svg.getBoundingClientRect(), t = x0 + (((e.clientX - r.left) / r.width) * W - L) / (W - L - R) * (x1 - x0);
    const near = opt.times.reduce((a, b) => (Math.abs(b[0] - t) < Math.abs(a[0] - t) ? b : a));
    tip.replaceChildren(el("div", {}, `${dayName(near[1])} ${clock(near[1])}`));
    for (const s of opt.series) {
      const p = s.points.reduce((a, b) => (Math.abs(b[0] - near[0]) < Math.abs(a[0] - near[0]) ? b : a), s.points[0]);
      if (!p || p[1] == null || Math.abs(p[0] - near[0]) > 1.8e6) continue;
      tip.append(el("div", {}, el("span", { class: "key", style: `border-color:var(--${s.color})` }), el("b", {}, opt.format(p[1])), " " + s.name));
    }
    cross.setAttribute("x1", x(near[0])); cross.setAttribute("x2", x(near[0]));
    cross.style.display = tip.style.display = "block";
    const px = (x(near[0]) / W) * r.width;
    tip.style.left = px > r.width / 2 ? "auto" : px + 10 + "px"; tip.style.right = px > r.width / 2 ? r.width - px + 10 + "px" : "auto";
  });
  svg.addEventListener("pointerleave", () => (cross.style.display = tip.style.display = "none"));
  return box;
}
export const legend = (items, prices) => el("div", { class: "legend" },
  items.map(([c, t, dash]) => el("span", {}, el("span", { class: "key", style: `border-color:var(--${c})${dash ? ";border-top-style:dashed" : ""}` }), t)),
  prices ? [["cheap", `under ${num(steps[0])} c`], ["mid", "in between"], ["high", `over ${num(steps[1])} c`]].map(([c, t]) => el("span", {}, el("span", { class: "box", style: `background:var(--${c})` }), t)) : []);
export const num = (v, d = 1) => (v == null ? "" : Number(v).toFixed(d));
export const row = (cells, tag = "td") => el("tr", {}, cells.map((c) => el(tag, {}, c)));

function comparison(days) {
  const sum = (side) => days.reduce((a, d) => ({
    import_kwh: a.import_kwh + d[side].import_kwh, cost: a.cost + d[side].cost_cents, fair: a.fair + d[side + "_fair"],
    network: a.network + (d[side].network_cents || 0), sold: a.sold + (d[side].export_kwh || 0), earned: a.earned + (d[side].export_cents || 0),
    evening: a.evening + d[side].evening_kwh, max: Math.max(a.max, d[side].max_grid_w), over: a.over + d[side].over_limit_minutes, soc: d[side].soc,
  }), { import_kwh: 0, network: 0, sold: 0, earned: 0, cost: 0, fair: 0, evening: 0, max: 0, over: 0, soc: 0 });
  const a = sum("real"), b = sum("sim"), hours = days.reduce((t, d) => t + d.real.hours, 0);
  const t = el("table", {}, row(["", "Copilot, measured", "Our plan, simulated"], "th"),
    row(["Cost, corrected for battery level", `€ ${num(a.fair / 100, 2)}`, `€ ${num(b.fair / 100, 2)}`]),
    row(["Cost of grid energy", `€ ${num(a.cost / 100, 2)}`, `€ ${num(b.cost / 100, 2)}`]),
    row(["Network energy and fees", `€ ${num(a.network / 100, 2)}`, `€ ${num(b.network / 100, 2)}`]),
    row(["Sold energy", `${num(a.sold)} kWh, € ${num(a.earned / 100, 2)}`, `${num(b.sold)} kWh, € ${num(b.earned / 100, 2)}`]),
    row(["Grid energy", `${num(a.import_kwh)} kWh`, `${num(b.import_kwh)} kWh`]),
    row(["Grid energy 18:00–21:00", `${num(a.evening, 2)} kWh`, `${num(b.evening, 2)} kWh`]),
    row(["Highest grid power", `${num(a.max, 0)} W`, `${num(b.max, 0)} W`]),
    row(["Minutes over the limit", num(a.over, 0), num(b.over, 0)]),
    row(["Battery at the end", `${num(a.soc, 0)} %`, `${num(b.soc, 0)} %`]));
  return el("section", {}, el("h2", {}, "Copilot and our plan, same hours"),
    el("p", {}, `${num(hours, hours < 10 ? 1 : 0)} hours. Our side is simulated with your real house use and solar.${hours < 24 ? " Less than one day is too short to compare: 1 % battery is already about 3 cents." : ""} The corrected cost counts energy still in the battery, so it is the fair number to compare. The network power charge is in its own table. Network energy is counted from version 0.2.0.`),
    el("div", { class: "scroll" }, t));
}

export const MONTH = (m) => new Date(m + "-15T12:00:00Z").toLocaleDateString("en-GB", { month: "long", year: "numeric", timeZone: "UTC" });
function power(p) {
  const kw = (w) => (w == null ? "none yet" : `${num(w / 1000, 2)} kW`);
  const since = p.since && p.since.slice(0, 7) === p.month ? `Counted since ${dayName(p.since)} ${clock(p.since)}, so an earlier peak this month is missing. ` : "";
  return el("section", {}, el("h2", {}, `Network power charge, ${MONTH(p.month)}`),
    el("p", {}, `${since}The highest 15-minute average in each time block sets the price for the whole month. A block is never billed lower than the block before it, and the lowest billed power is ${num(p.minimum_kw)} kW. Prices include VAT.`),
    p.old_prices ? el("p", {}, "This version has no network prices for this year. The last known prices are used.") : [],
    el("div", { class: "scroll" }, el("table", {}, row(["Block", "€ per kW", "Copilot, highest", "Copilot, billed", "Our plan, highest (simulated)", "Our plan, billed"], "th"),
      p.blocks.map((b) => row([b.block, num(b.price, 2), kw(b.real), `${num(b.real_billed, 2)} kW`, kw(b.sim), `${num(b.sim_billed, 2)} kW`])),
      row(["Month so far", "", "", `€ ${num(p.real_cost, 2)}`, "", `€ ${num(p.sim_cost, 2)}`]))));
}

function changes(items, watched) {
  const value = (v, u) => ({ on: "On", off: "Off" }[v] ?? v) + (u ? ` ${u}` : "");
  const body = [...items].reverse().map((c, i, all) => {
    const same = i && all[i - 1].time === c.time; // one moment, several settings: write the situation once
    const line = row([same ? "" : `${dayName(c.time)} ${c.time_unknown ? "before " : ""}${clock(c.time)}`, c.setting, value(c.old, c.unit), value(c.new, c.unit),
      ...(same ? ["", "", "", "", "", ""] : [`${num(c.soc, 0)} %`, num(c.load_w, 0), num(c.solar_w, 0), num(c.grid_w, 0), num(c.price_cents), c.block])]);
    line.children[1].className = "l";
    return line;
  });
  const head = row(["Time", "Setting", "Before", "After", "Battery", "House W", "Solar W", "Grid W", "Price c", "Block"], "th");
  head.children[1].className = "l";
  return el("section", {}, el("h2", {}, "Settings changed in the inverter"),
    el("p", {}, `${watched} settings are compared once a minute. Solarman normally reads them every 5 minutes, so a change can be shown up to 5 minutes late. The list shows what changed, not who changed it: Copilot, or a person.`),
    body.length ? el("div", { class: "scroll" }, el("table", {}, head, body)) : el("p", {}, "No change seen yet."));
}

function forecast(f, now) {
  const at = f.points.map((p) => [ms(p[0]), p[0]]), pts = (k) => f.points.map((p) => [ms(p[0]), p[k]]);
  const draw = (label, keys) => {
    const series = keys.map(([k, name, color, dash]) => ({ name, color, dash, points: pts(k) }));
    const top = Math.max(1000, ...series.flatMap((s) => s.points.map((p) => p[1] || 0))), step = top > 8000 ? 4000 : top > 4000 ? 2000 : top > 2000 ? 1000 : 500;
    const max = Math.ceil(top / step) * step;
    return [legend(keys.map(([, name, color, dash]) => [color, name, dash])),
      chart({ label, max, now, ticks: Array.from({ length: max / step + 1 }, (_, i) => i * step), format: (v) => `${num(v / 1000)} kW`, times: at, series })];
  };
  const learned = f.days_used >= 3, change = Math.round((f.day_factor - 1) * 100);
  const other = f.points.some((p) => p[3] != null && p[2] != null && Math.abs(p[3] - p[2]) > 20);
  const state = !f.panels ? "Your panels are not entered in Configure, so the solar forecast is only the average of your last 5 days. It does not know tomorrow's weather."
    : !f.service ? "The weather service has not answered yet, so the solar forecast is only the average of your last 5 days."
    : learned && f.better === false ? "The solar forecast is the weather service's own. A correction from your past days would have been worse in the last days, so it is not used now."
    : learned ? `The solar forecast is corrected from ${f.days_used} past days: it is ${change === 0 ? "about the same as" : `about ${Math.abs(change)} % ${change < 0 ? "lower" : "higher"} than`} what the weather service says. Each hour of the day has its own correction.`
    : `The solar forecast is not corrected yet. It needs 3 usable days, and it has ${f.days_used}.`;
  const kwh = (v) => (v == null ? "" : num(v)), days = f.days || [];
  return [
    el("section", {}, el("h2", {}, "Solar: forecast and real"), el("p", {}, state),
      draw("Solar power, forecast and real", [[1, "Real", "real"], [2, "Our forecast", "ours"], ...(other ? [[3, "Weather service, not corrected", "muted", true]] : [])]),
      el("p", {}, "Yesterday and today show the forecast as it was at midnight, or when the program first ran that day.")),
    el("section", {}, el("h2", {}, "House use: forecast and real"), el("p", {}, "The forecast is an average of your last days, so short peaks (heat pump, stove) are not in it. The plan adds your safety margin on top."),
      draw("House use, forecast and real", [[4, "Real", "real"], [5, "Our forecast", "ours"]])),
    days.length ? el("section", {}, el("h2", {}, "Forecast and real, each day"),
      el("p", {}, `Energy in kWh, only for the hours that have both a forecast and real data.${f.miss ? ` Average solar miss over ${f.miss_days} full ${f.miss_days === 1 ? "day" : "days"}: weather service ${num(f.miss[0])} kWh, our forecast ${num(f.miss[1])} kWh.` : ""}`),
      el("div", { class: "scroll" }, el("table", {},
        row(["Day", "Hours", "Weather service", "Our solar forecast", "Real solar", "Solar maybe reduced", "House forecast", "Real house use"], "th"),
        days.map((d) => row([dayName(d.day), num(d.hours), kwh(d.raw), kwh(d.used), kwh(d.solar), d.reduced_hours ? `${num(d.reduced_hours)} h` : "no", kwh(d.house_forecast), kwh(d.house)])))),
      el("p", {}, "Maybe reduced: the battery was nearly full, or not in use, and nothing was bought. The inverter may then make less solar power than the panels could give. These hours are not used for learning or for the average miss.")) : [],
  ].flat();
}

// The graph and the table of one plan. The page Compare shows the plans for other suppliers in the same way.
export function planParts(plan, size = {}) {
  const lo = Math.min(...plan.map((s) => s.price)), hi = Math.max(...plan.map((s) => s.price));
  const same = hi - lo < 1; // one price all day, so no colours for cheap and dear
  steps = same ? [-Infinity, Infinity] : [lo + (hi - lo) / 3, lo + (hi - lo) * 2 / 3];
  const times = plan.map((s) => [ms(s.start), s.start]), bands = plan.map((s) => ({ from: ms(s.start), to: ms(s.start) + 9e5, level: level(s.price) }));
  const [t0, t1] = [times[0][0], times.at(-1)[0]];
  const graph = (el("section", {}, el("h2", {}, "Planned battery level, next 36 hours"), legend([["ours", "Battery level"]], !same),
    chart({ ...size, label: "Planned battery level", from: t0, to: t1, max: 100, ticks: [0, 25, 50, 75, 100], format: (v) => `${num(v, 0)} %`, times, bands,
      series: [{ name: "battery", color: "ours", points: plan.map((s) => [ms(s.start) + 9e5, s.soc]) }] })));
  const body = [];
  for (let i = 0; i < plan.length;) { // join equal neighbours, at most one hour, so the table stays short
    let j = i + 1;
    while (j < plan.length && plan[j].action === plan[i].action && plan[j].price === plan[i].price && plan[j].reason === plan[i].reason && plan[j].extra_w === plan[i].extra_w && plan[j].block === plan[i].block && plan[j].grid_limit_w === plan[i].grid_limit_w && plan[j].start.slice(0, 13) === plan[i].start.slice(0, 13)) j++;
    const g = plan.slice(i, j), avg = (k) => g.reduce((a, s) => a + s[k], 0) / g.length;
    const tr = el("tr", { class: level(g[0].price) }, el("td", {}, `${i === 0 || clock(g[0].start) === "00:00" ? dayName(g[0].start) + " " : ""}${clock(g[0].start)}`), el("td", { class: "p" }, num(g[0].price)), el("td", {}, g[0].block ?? ""), el("td", {}, num(g[0].grid_limit_w, 0)),
      el("td", { class: "l" }, ACTION[g[0].action] + (g[0].grid_charge ? `, ${Math.max(...g.map((s) => s.grid_charge_current))} A to ${num(g[0].target_soc, 0)} %` : g[0].sell_w ? `, ${num(Math.max(...g.map((s) => s.sell_w)) / 1000, 1)} kW` : "")),
      el("td", {}, num(avg("load_w"), 0) + (g[0].extra_w ? ` (${num(g[0].extra_w, 0)} added)` : "")), el("td", {}, num(avg("pv_w"), 0)), el("td", {}, num(avg("grid_w"), 0)), el("td", {}, num(g.at(-1).soc, 0)), el("td", { class: "l" }, g[0].reason));
    body.push(tr); i = j;
  }
  const table = (el("section", {}, el("h2", {}, "Plan"), el("p", {}, "House use and solar are forecasts. Prices include energy, network energy and VAT. The limit can be lower than your setting, to keep the network power charge down."), el("div", { class: "scroll" },
    el("table", {}, el("tr", {}, el("th", {}, "Time"), el("th", {}, "Price c"), el("th", {}, "Block"), el("th", {}, "Limit W"), el("th", { class: "l" }, "What"), el("th", {}, "House W"), el("th", {}, "Solar W"), el("th", {}, "Grid W"), el("th", {}, "Battery %"), el("th", { class: "l" }, "Why")), body))));
  return [graph, table];
}

export function render(root, data, own) {
  const wrap = el("div", { class: "wrap" });
  wrap.append(el("h1", {}, data.title || "Battery plan"), el("p", {}, data.subtitle || "Test stage. This page only reads and plans. Copilot controls the battery."));
  if (data.problem) wrap.append(el("section", { class: "note" }, el("p", {}, data.problem)));
  if (data.storm) wrap.append(el("section", { class: "note" }, el("p", {}, "Storm button is on: the plan fills the battery and keeps it full.")));
  for (const a of data.alerts || []) wrap.append(el("section", { class: "note" }, el("p", {}, `Weather warning: ${a.event}, ${a.area}, ${a.when}`)));

  if (own) wrap.append(own);

  const plan = data.plan || [];
  if (plan.length) {
    const p = plan[0], c = data.copilot || {}, any = Object.values(c).some((v) => v != null);
    const cp = (v, u) => (v == null ? "not chosen" : `${num(v, 0)} ${u}`);
    wrap.append(el("section", {}, el("h2", {}, `Now: ${ACTION[p.action]}`), el("p", {}, p.reason),
      el("div", { class: "scroll" }, el("table", {}, row(["", "Copilot has set", "Our plan would set"], "th"),
        row(["Grid limit", any ? cp(c.copilot_limit, "W") : "not chosen", `${p.grid_limit_w} W`]),
        row(["Battery target", cp(c.copilot_soc, "%"), `${num(p.target_soc, 0)} %`]),
        row(["Grid charging", c.copilot_charge ?? "not chosen", p.grid_charge ? "On" : "Off"]),
        row(["Charging current", cp(c.copilot_current, "A"), p.grid_charge ? `${p.grid_charge_current} A` : "not used"]),
        ...(p.sell_w ? [row(["Sell from the battery", "", `${p.sell_w} W, down to ${num(p.target_soc, 0)} %`])] : []),
        row(["Battery now", `${num(data.now?.soc, 0)} %`, `${num(data.sim_soc, 0)} % (simulated)`])))));
    wrap.append(...planParts(plan));
  }
  if (data.forecast) wrap.append(...forecast(data.forecast, data.now?.time ? ms(data.now.time) : 0));
  if (data.days?.length) wrap.append(comparison(data.days));
  if (data.power) wrap.append(power(data.power));
  if (data.settings_watched) wrap.append(changes(data.changes || [], data.settings_watched));
  const track = data.track || [];
  if (track.length > 1) {
    const times = track.map((r) => [ms(r[0]), r[0]]), pts = (k) => track.map((r) => [ms(r[0]), r[k]]);
    const names = [["real", "Copilot, measured"], ["ours", "Our plan, simulated"]];
    const top = Math.max(7000, ...track.map((r) => r[3] || 0));
    wrap.append(el("section", {}, el("h2", {}, "Battery level so far"), legend(names),
      chart({ label: "Battery level so far", max: 100, ticks: [0, 25, 50, 75, 100], format: (v) => `${num(v, 0)} %`, times, series: [{ name: names[0][1], color: "real", points: pts(1) }, { name: names[1][1], color: "ours", points: pts(2) }] })));
    wrap.append(el("section", {}, el("h2", {}, "Grid power so far"), legend(names),
      chart({ label: "Grid power so far", max: top, ticks: [0, 2000, 4000, 6000], format: (v) => `${num(v / 1000)} kW`, times, series: [{ name: names[0][1], color: "real", points: pts(3) }, { name: names[1][1], color: "ours", points: pts(4) }] })));
  }
  if (data.days?.length > 1) wrap.append(el("section", {}, el("h2", {}, "Each day"), el("div", { class: "scroll" }, el("table", {},
    row(["Day", "Copilot €", "Our plan € (simulated)", "Copilot kWh", "Our plan kWh"], "th"),
    data.days.map((d) => row([dayName(d.day), num(d.real_fair / 100, 2), num(d.sim_fair / 100, 2), num(d.real.import_kwh), num(d.sim.import_kwh)])))), el("p", {}, "Costs are corrected for the battery level at the end of each day.")));
  root.replaceChildren(el("style", {}, CSS), wrap);
}

if (!customElements.get("evenpeak-panel")) {
  customElements.define("evenpeak-panel", class extends HTMLElement {
    set hass(hass) {
      this._hass = hass;
      if (!this._timer && this.isConnected) this._start();
    }
    connectedCallback() { if (this._hass) this._start(); }
    disconnectedCallback() { clearInterval(this._timer); this._timer = null; }
    _start() {
      if (!this.shadowRoot) this.attachShadow({ mode: "open" });
      clearInterval(this._timer);
      this._timer = setInterval(() => this._load(), 60000);
      this._load();
    }
    async _changes() { // "Change the plan" is in its own file. Without it the page still shows everything else.
      try { await import("./own.js"); } catch (e) { return null; }
      const own = document.createElement("evenpeak-own");
      own.send = (body) => this._hass.callApi("POST", "evenpeak/own", body);
      own.addEventListener("changed", () => this._load());
      return own;
    }
    async _load() {
      this._own ??= this._changes();
      const own = await this._own;
      if (own?.open && this.shadowRoot.childElementCount) return; // somebody is filling in the form
      try {
        const data = await this._hass.callApi("GET", "evenpeak/data");
        if (own?.open && this.shadowRoot.childElementCount) return;
        own?.show(data);
        render(this.shadowRoot, data, own);
      }
      catch (e) { if (!this.shadowRoot.childElementCount) this.shadowRoot.append(el("p", {}, "The plan could not be loaded. Is Evenpeak running?")); }
    }
  });
}
