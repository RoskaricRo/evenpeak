// The energy page. It reads the same data as the Battery plan page and has one button that writes to the inverter: "Put everything back" (saved.js).
import { createScene } from "./scene.js";
import { Charts, clock, dayName, level, model, sum } from "./charts.js";
import { drawFlat } from "./flat.js";
import "./box.js";
import "./saved.js";
import { kindOf, skyOf } from "./weather.js";

const LIGHT = "--bg:#fff;--ink:#14202b;--soft:#586673;--line:#dfe5ea;--card:#f5f7f8;--sun:#d98e00;--grid:#2f7de1;--bat:#0d9a78;--use:#8794a0;--limit:#c4362f;--p1:#d9f0e6;--p2:#eaeef1;--p3:#ffd9c7;--pop:#ffffffee;--figs:#123a4d;color-scheme:light;";
const DARK = "--bg:#0f1317;--ink:#eef2f5;--soft:#a3b0bb;--line:#2a343d;--card:#171d23;--sun:#c98500;--grid:#3f8ae8;--bat:#17a07a;--use:#71808d;--limit:#f0776f;--p1:#143831;--p2:#1f272e;--p3:#5c2f20;--pop:#1b232af2;--figs:#0c2430;color-scheme:dark;";
const PAGE = `<style>
:host{${LIGHT}display:block;min-height:100%;background:var(--bg);color:var(--ink);font:16px/1.5 Roboto,system-ui,-apple-system,"Segoe UI",sans-serif;font-variant-numeric:tabular-nums;overflow-x:hidden}
:host([dark]){${DARK}}
*{box-sizing:border-box;min-width:0}[hidden]{display:none!important}h1,h2,p{margin:0}h1{font-size:clamp(28px,4vw,46px);line-height:1.08;font-weight:600;letter-spacing:-.02em;text-wrap:balance}
h2{font-size:21px;line-height:1.2;font-weight:600;letter-spacing:-.01em}h2+p,.note2{color:var(--soft);font-size:15px;margin-top:3px}
.w{max-width:1320px;margin:0 auto;padding:0 max(16px,3vw)}
.seg{display:inline-flex;gap:4px}button{font:inherit;color:var(--ink);background:none;border:1px solid var(--line);border-radius:22px;padding:0 16px;min-height:44px;cursor:pointer}
button[aria-pressed=true]{background:var(--ink);color:var(--bg);border-color:var(--ink)}button:focus-visible{outline:3px solid var(--grid);outline-offset:2px}
.go{display:inline-flex;align-items:center;min-height:44px;padding:0 18px;margin:10px 0 6px;border-radius:22px;background:var(--ink);color:var(--bg);font-weight:600;text-decoration:none}.go[hidden]{display:none}.go:focus-visible{outline:3px solid var(--grid);outline-offset:2px}#logo{display:block;margin-bottom:8px}.hero{position:relative;overflow:hidden;height:clamp(560px,52vw,700px)}.hero canvas{position:absolute;inset:0;width:100%;height:100%;touch-action:pan-y;cursor:grab}.hero canvas:active{cursor:grabbing}
.hero.flat{height:auto}.hero.flat canvas,.hero.flat .turn,.hero.flat .tagp{display:none}#flat{display:none;width:100%}.hero.flat #flat{display:block}
.dot{animation:run var(--t) linear infinite}@keyframes run{to{stroke-dashoffset:-48}}@media(prefers-reduced-motion:reduce){.dot,.fall{animation:none!important}}.fall{animation:fall var(--t) linear infinite}@keyframes fall{from{transform:none}to{transform:translateY(50%)}}.fall{transform-box:fill-box}
.say{position:absolute;inset:0 0 auto;padding-top:clamp(18px,3vw,44px);pointer-events:none}.say h1{max-width:470px}.say h1,.say p{width:fit-content}.say p{margin-top:10px;font-size:17px}
#menu{position:absolute;right:12px;top:12px;width:48px;padding:0;border:0;background:var(--chip);color:var(--chipink);font-size:20px;z-index:2}
.tagp{position:absolute;left:0;top:0;pointer-events:none;will-change:transform}.tagp span{position:absolute;transform:translate(-50%,-100%);white-space:nowrap;padding:7px 13px;border-radius:14px;font-size:14px;line-height:1.25;background:var(--chip);color:var(--chipink);box-shadow:0 4px 18px #0002}
.tagp b{display:block;font-size:21px;font-weight:600}
.turn{position:absolute;right:max(16px,3vw);bottom:18px;display:flex;gap:6px}.turn button{width:48px;padding:0;background:var(--chip);color:var(--chipink);border:0;font-size:20px}
.warn{background:#fbb315;color:#231a00}.warn p{padding-block:9px}
.fig{background:var(--figs);color:#fff}.fig .w{display:grid;grid-template-columns:repeat(4,minmax(0,1fr));gap:36px;padding-block:clamp(22px,2.6vw,34px)}
.fig b{display:block;font-size:clamp(30px,3.2vw,42px);line-height:1.1;font-weight:600;letter-spacing:-.02em;white-space:nowrap}.fig small{font-size:18px;font-weight:500}
.fig p{color:#c9dae3;font-size:15px}.fig .h{color:#fff;margin-bottom:4px}
.tag{display:inline-block;border:1px dashed currentColor;border-radius:12px;padding:0 9px;font-size:13px}
main{display:grid;grid-template-columns:repeat(2,minmax(0,1fr));gap:20px;padding-block:clamp(20px,3vw,40px)!important}
section{background:var(--card);border-radius:18px;padding:20px 20px 14px;position:relative}.full{grid-column:1/-1}
section svg{display:block;width:100%;margin-top:12px;touch-action:pan-y;overflow:visible}section svg text{font-size:13px;fill:var(--soft)}section svg .n{fill:var(--ink);font-weight:600;font-size:15px}
.top{display:flex;flex-wrap:wrap;gap:12px;justify-content:space-between}
.key{display:flex;flex-wrap:wrap;gap:4px 18px;font-size:14px;color:var(--soft);margin-top:8px}.key i{display:inline-block;width:12px;height:12px;border-radius:4px;margin-right:6px;vertical-align:-1px}.key i.l{height:0;width:20px;border-top:2px dashed var(--ink);border-radius:0;vertical-align:4px}.key i.s{height:0;width:14px;border-top:3px solid var(--ink);border-radius:0;vertical-align:4px}
.pop{position:absolute;pointer-events:none;background:var(--pop);border-radius:12px;box-shadow:0 6px 26px #0003;padding:9px 13px;font-size:14px;line-height:1.5;white-space:nowrap;display:none;z-index:3}.pop b{font-weight:600}.pop i{display:inline-block;width:9px;height:9px;border-radius:3px;margin-right:7px}
#ch{border-collapse:collapse;width:100%;max-width:640px;margin-top:10px}#ch th,#ch td{padding:7px 0 7px 16px;text-align:right;border-top:1px solid var(--line)}#ch th{color:var(--soft);font-weight:400;font-size:14px;border:0}#ch th:first-child,#ch td:first-child{text-align:left;padding-left:0}#ct b{color:var(--limit)}
footer{color:var(--soft);font-size:14px;padding-bottom:40px!important}
@media(max-width:860px){main{grid-template-columns:minmax(0,1fr)}.fig .w{grid-template-columns:repeat(2,minmax(0,1fr));gap:24px 18px}.say p{font-size:15px}.tagp b{font-size:17px}.tagp span{font-size:13px;padding:5px 10px}section{padding:16px 14px 12px;border-radius:14px}}
@media(max-width:600px){.hero{height:620px}.say h1{padding-right:48px}}
</style>
<div class="hero" id="hero"><canvas id="gl" aria-label="3D picture of the house, the sun, the battery and the power grid. Drag to turn it."></canvas><svg id="flat" role="img" aria-label="Picture of the house, the sun, the battery and the power grid"></svg>
<div class="tagp" id="t-sun"><span></span></div><div class="tagp" id="t-house"><span></span></div><div class="tagp" id="t-grid"><span></span></div><div class="tagp" id="t-battery"><span></span></div>
<div class="say"><div class="w"><div><h1 id="head">Loading</h1><p id="sub"></p></div></div></div><button id="menu" aria-label="Open the menu" hidden>☰</button>
<div class="turn"><button id="tl" aria-label="Turn left">←</button><button id="tr" aria-label="Turn right">→</button></div></div>
<div id="warn"></div><div class="fig" hidden><div class="w" id="f"></div></div>
<main class="w" hidden>
<section class="full"><div class="top"><div><h2>Where the power comes from, and where it goes</h2><p>Above the line is power coming in. Below the line is power being used or stored. Blue below the line is sold.</p></div>
<span class="seg" id="days"><button id="d-1" aria-pressed="false">Yesterday</button><button id="d0" aria-pressed="true">Today</button><button id="d1" aria-pressed="false">Tomorrow</button></span></div>
<div class="key"><span><i style="background:var(--sun)"></i>Sun</span><span><i style="background:var(--grid)"></i>Grid</span><span><i style="background:var(--bat)"></i>Battery</span><span><i style="background:var(--use)"></i>House use</span><span>Pale: our plan, simulated</span><span>Scale in kW</span></div><svg id="a"></svg><div class="pop"></div></section>
<section><h2>Solar: forecast and real</h2><p id="bt"></p><div class="key"><span><i style="background:var(--sun)"></i>Real</span><span><i class="l"></i>Forecast</span><span id="bm"><i style="background:var(--ink);opacity:.16"></i>Usual miss</span><span>Scale in kW</span></div><svg id="b"></svg><p class="note2" id="bn"></p><div class="pop"></div></section>
<section><h2>House use: forecast and real</h2><p id="ut"></p><div class="key"><span><i style="background:var(--use)"></i>Real</span><span><i class="l"></i>Forecast</span><span id="um"><i style="background:var(--ink);opacity:.16"></i>Usual miss</span><span>Scale in kW</span></div><svg id="u"></svg><p class="note2" id="un"></p><div class="pop"></div></section>
<section class="full"><h2>Battery and price</h2><p>The colours behind the line show the price in cents, with network energy and VAT.</p><a class="go" href="/evenpeak/prices">Change prices</a> <a class="go" id="own" href="/evenpeak/plan">Change the plan</a><div class="key"><span><i style="background:var(--bat)"></i>Battery, real</span><span><i class="l"></i>Our plan, simulated</span><span>Scale in %</span></div><svg id="c"></svg><p class="note2" id="cn"></p><div class="pop"></div></section>
<section><h2>Where the energy went</h2><p id="dt"></p><svg id="d"></svg></section>
<section><h2>Highest grid power this month</h2><p id="pt"></p><div class="key"><span><i style="background:var(--grid)"></i>Copilot, measured</span><span><i class="s"></i>Our plan, simulated</span></div><svg id="p"></svg><p class="note2" id="ps"></p></section>
<section class="full"><h2 id="ht">House use</h2><p>Stronger blue means more power, for example when the heat pump and the stove run together.</p><svg id="h"></svg></section>
<section class="full"><evenpeak-box id="box"></evenpeak-box></section>
<section class="full"><h2>Connection to the inverter</h2><p id="ct"></p><table id="ch"></table><p class="note2" id="cs"></p></section>
<section class="full" id="sv" hidden><evenpeak-saved id="saved"></evenpeak-saved></section>
</main><footer class="w"><img id="logo" alt="Evenpeak" height="34"> <span id="mode"></span> The plan with its reasons, and the comparison, are on the page Battery plan.</footer>`;

const k = (v, n = 1) => v.toFixed(n), still = () => matchMedia("(prefers-reduced-motion:reduce)").matches;

function sentence(n) {
  const sun = n.pv > .2, buys = n.grid > .3;
  if (n.battery > .1) return !sun || n.pv < .3 * n.battery ? "The battery fills from the grid" : n.pv > n.load + .1 && !buys ? "The sun runs the house and fills the battery" : "Sun and grid fill the battery";
  if (n.battery < -.1) return buys ? "Battery and grid run the house together" : sun ? "Sun and battery run the house" : n.hour >= 16 ? "The battery carries the evening" : "The battery runs the house";
  if (n.grid < -.2) return "The sun runs the house, and the rest is sold";
  return sun && !buys ? "The sun runs the house" : sun ? "Sun and grid run the house" : "The grid runs the house";
}

class Show extends HTMLElement {
  set hass(h) { this._hass = h; const dark = !!h.themes?.darkMode; if (this.shadowRoot && dark !== this.hasAttribute("dark")) { this.toggleAttribute("dark", dark); this._paint(); } }
  set narrow(v) { this._narrow = v; if (this.shadowRoot) this.$("menu").hidden = !v; }
  $(id) { return this.shadowRoot.getElementById(id); }

  connectedCallback() {
    if (!this.shadowRoot) this.attachShadow({ mode: "open" });
    this.shadowRoot.innerHTML = PAGE; this.day = 0; this.toggleAttribute("dark", !!this._hass?.themes?.darkMode); this.$("menu").hidden = !this._narrow;
    this.charts = new Charts(this.shadowRoot);
    try { this.view = createScene(this.$("gl"), Object.fromEntries(["sun", "house", "battery", "grid"].map((n) => [n, this.$("t-" + n)])), still(), ["head", "sub", "menu", "tl", "tr"].map((n) => this.$(n))); }
    catch (e) { console.info("Evenpeak: no 3D on this device, showing the drawn picture.", e); this.view = null; this.$("hero").classList.add("flat"); }
    this.$("tl").onclick = () => this.view?.turnBy(-.35); this.$("tr").onclick = () => this.view?.turnBy(.35);
    this.$("menu").onclick = () => this.dispatchEvent(new CustomEvent("hass-toggle-menu", { bubbles: true, composed: true }));
    this.$("days").onclick = (e) => { if (!e.target.id.startsWith("d") || e.target.id === "days") return; this.day = +e.target.id.slice(1); for (const b of this.$("days").children) b.setAttribute("aria-pressed", b === e.target); this._graphs(); };
    this._size = new ResizeObserver(() => { this.view?.size(); this._graphs(); if (!this.view) this._paint(); }); this._size.observe(this.$("hero"));
    this._seen = new IntersectionObserver((e) => this.view?.run(e[0].isIntersecting)); this._seen.observe(this.$("hero"));
    this._timer = setInterval(() => this._load(), 60000); this._load();
  }
  disconnectedCallback() { clearInterval(this._timer); this._size?.disconnect(); this._seen?.disconnect(); this.view?.stop(); this.view = null; }

  async _load() {
    if (!this._hass) { this._wait ??= setTimeout(() => { this._wait = null; if (this.isConnected) this._load(); }, 300); return; }
    try { this.data = await this._hass.callApi("GET", "evenpeak/show"); this._late = false; this.shadowRoot.querySelector(".go").hidden = this._hass.user?.is_admin === false; } catch (e) { this._late = true; }
    if (this.isConnected) { this._paint(); this._graphs(); }
  }

  _warn() {
    const d = this.data, list = this._late ? ["No answer from Evenpeak. The page shows the last known values."] : [];
    if (d?.problem) list.push(d.problem);
    this.$("logo").src = new URL(this.hasAttribute("dark") ? "dark_logo.svg" : "logo.svg", import.meta.url).href;
    this.shadowRoot.querySelector("#mode").textContent = d?.mode ?? "";
    if (d?.storm) list.push("Storm button is on: our plan fills the battery and keeps it full.");
    for (const a of d?.alerts || []) list.push(`Weather warning: ${a.event}, ${a.area}, ${a.when}`);
    this.$("warn").replaceChildren(...list.map((t) => { const b = document.createElement("div"), p = document.createElement("p"); b.className = "warn"; p.className = "w"; p.textContent = t; b.append(p); return b; }));
  }

  _paint() {
    const d = this.data; this._warn();
    if (!d) { if (this._late) this.$("head").textContent = "Evenpeak does not answer"; this._sky(12, 7, 17); return; }
    const hour = +d.time.slice(11, 13) + d.time.slice(14, 16) / 60, m = d.now, today = d.days[1], D = model(today), at = Math.floor(hour * 4);
    const sky = kindOf(d.weather), degrees = d.weather?.temperature; this._sky(hour, d.sun.sunrise, d.sun.sunset, sky);
    const outside = sky ? ` ${sky.say}${degrees == null ? "" : `, ${String(Math.round(degrees)).replace("-", "−")} °C`}.` : "", date = dayName(today.day, { weekday: "long", day: "numeric", month: "long" });
    this.shadowRoot.querySelector(".fig").hidden = this.shadowRoot.querySelector("main").hidden = false;
    const price = D[at]?.price ?? D.find((r) => r.price)?.price ?? 0, now = level(D, price); let end = at; while (end < 96 && level(D, D[end].price ?? price) === now) end++;
    const word = ["cheap", "at a normal price", "expensive"][now - 1], until = end < 96 ? ` until ${clock(end)}` : " until midnight";
    this.$("sub").textContent = `${date}, ${d.time.slice(11, 16)}.${outside} Grid power is ${word}${until}.`;
    const tags = ["sun", "house", "battery", "grid"].map((n) => this.$("t-" + n));
    if (m.soc == null) { this.$("head").textContent = "Waiting for the sensors"; for (const t of tags) t.hidden = true; }
    else {
      const n = { hour, rise: d.sun.sunrise, set: d.sun.sunset, pv: Math.max(0, m.pv) / 1000, load: m.load / 1000, battery: -m.battery / 1000, grid: m.grid / 1000, soc: m.soc, sky }, dark = this.hasAttribute("dark");
      this.$("head").textContent = sentence(n);
      const put = (t, a, b) => { t.hidden = false; t.firstElementChild.innerHTML = `<b>${a}</b>${b}`; }, b = Math.abs(n.battery);
      put(tags[0], k(n.pv) + " kW", "from the sun"); tags[0].hidden = n.pv < .05; put(tags[1], k(n.load) + " kW", "house uses");
      put(tags[2], k(n.soc, 0) + " %", b < .05 ? "resting" : `${n.battery > 0 ? "charging" : "giving"} ${k(b)} kW`); put(tags[3], k(Math.abs(n.grid)) + " kW", n.grid < -.05 ? "sold" : "from the grid");
      this.view ? this.view.update(n, dark) : drawFlat(this.$("flat"), n, dark);
    }
    const made = sum(D, (r) => r.real && r.pv), known = D.filter((r) => r.fc != null).length, peak = d.power && Math.max(0, ...d.power.blocks.map((b) => b.real || 0)) / 1000;
    const since = d.power?.since?.slice(0, 7) === d.power?.month && d.power?.since ? dayName(d.power.since.slice(0, 10), { day: "numeric", month: "long" }) : "";
    const gain = (d.compare.real - d.compare.sim) / 100, days = Math.max(1, Math.round(d.compare.hours / 24));
    const box = (h, v, unit, p) => `<div><p class="h">${h}</p><b>${v} <small>${unit}</small></b><p>${p}</p></div>`;
    if (d.health) this._health(d.health);
    if (d.box) { const b = this.$("box"); b.hass = this._hass; b.admin = this._hass.user?.is_admin !== false; b.show(d.box, d.time);
      if (b.admin) { this.$("sv").hidden = false; const s = this.$("saved"); s.hass = this._hass; s.refresh(); } }
    this.$("f").innerHTML = box("Solar today", k(made), "kWh", known > 90 ? `${k(sum(D, (r) => r.fc))} kWh expected for the day` : "until now")
      + (d.power ? box(since ? "Highest grid power" : "Highest grid power this month", k(peak), "kW", `${since ? `Counted only since ${since}. ` : ""}Limit today ${k(d.limit / 1000)} kW`) : box("Grid power now", m.grid == null ? "" : k(m.grid / 1000), "kW", `Limit today ${k(d.limit / 1000)} kW`))
      + box("Price now", k(price), "cents", `${word[0].toUpperCase() + word.slice(1)}${until}`)
      + (d.compare.hours < 24 ? box("Our plan against Copilot", "–", "", "Shown after one full day") : box("Our plan against Copilot", "€ " + k(Math.abs(gain), 2), gain >= 0 ? "less" : "more", `in ${days} ${days === 1 ? "day" : "days"} <span class="tag">our side simulated</span>`));
  }

  _sky(hour, rise, set, kind = null) {
    const night = hour < rise || hour > set, dark = this.hasAttribute("dark"), h = this.$("hero").style, grey = skyOf(kind, night, dark);
    h.background = night ? "radial-gradient(ellipse at 60% 75%,#33406f,#0b1228 75%)" : dark ? "linear-gradient(#17384f,#4d7486)" : "linear-gradient(#a5d6f3,#fdf3df)"; if (grey) h.background = `linear-gradient(${grey})`; h.color = night || dark ? "#fff" : "#0f2230";
    h.setProperty("--chip", night || dark ? "#101a2bd9" : "#ffffffe0"); h.setProperty("--chipink", night || dark ? "#fff" : "#14202b"); return night;
  }

  _health(h) { // small problems are only shown here; Home Assistant gives a notification for the big ones
    const t = (iso) => (iso ? `${iso.slice(0, 10) === this.data.time.slice(0, 10) ? "" : dayName(iso.slice(0, 10), { day: "numeric", month: "short" }) + ", "}${iso.slice(11, 16)}` : "");
    const el = (tag, text) => { const e = document.createElement(tag); e.textContent = text; return e; }, a = h.today, all = h.total;
    const say = h.major ? el("b", h.major) : h.gap_since ? `No new reading since ${t(h.gap_since)}. This often ends by itself.` : h.state === "ok" ? "Everything works. No problem today." : "It works now. There were small problems today.";
    this.$("ct").replaceChildren(say);
    const rows = [["Gaps in the readings", "gaps", a.gap_minutes ? ` (${Math.round(a.gap_minutes)} min)` : ""], ["Failed writes", "write_errors"]];
    if (h.mode === "control" || all.foreign) rows.push(["Important settings changed by something else", "foreign"]);
    if (h.proxy != null) rows.push(["Proxy: read errors", "proxy_read_errors"], ["Proxy: failed tries, most repaired by itself", "proxy_failed_tries"], ["Proxy: write errors", "proxy_write_errors"], ["Proxy: refused writes", "proxy_refused"]);
    const line = (cells, tag) => { const r = document.createElement("tr"); r.append(...cells.map((c) => el(tag, c))); return r; };
    this.$("ch").replaceChildren(line(["", "Today", "Total", "Last"], "th"), ...rows.map(([name, key, more = ""]) => line([name, Math.round(a[key]) + more, Math.round(all[key]), t(h.last[key]) || "never"], "td")));
    const begun = h.since ? `Counted since ${dayName(h.since.slice(0, 10), { day: "numeric", month: "long" })}. ` : "";
    this.$("cs").textContent = begun + (h.mode === "control" ? "" : "Evenpeak does not write to the inverter in this working mode, so there can be no failed writes. ")
      + (h.proxy == null ? "Single Modbus errors can be counted only by the proxy Evengate." : h.proxy ? "" : "The proxy does not answer now, so its numbers can be old. ")
      + (h.watchdog ? ` ${h.watchdog}` : "");
  }

  _graphs() { const d = this.data; if (d) this.charts.draw(d, this.day, +d.time.slice(11, 13) + d.time.slice(14, 16) / 60); }
}
if (!customElements.get("evenpeak-show")) customElements.define("evenpeak-show", Show);
