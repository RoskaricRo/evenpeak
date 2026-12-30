// The washing page: one big light that says if now is a good time to run the washing machine or the dryer.
// In Slovenian. It only reads, and it changes nothing.
const LIGHT = "--bg:#eef3f4;--ink:#12242c;--soft:#51646d;--panel:#fff;--rim:#cfd9dd;--rim2:#f7fafb;--track:#dbe4e7;color-scheme:light;";
const DARK = "--bg:#0d1518;--ink:#eef4f6;--soft:#a2b3bb;--panel:#162126;--rim:#33444c;--rim2:#25343b;--track:#26343a;color-scheme:dark;";
const COLORS = { green: ["#1fae6b", "#0b7a47"], yellow: ["#ffc02e", "#d98f00"], red: ["#f0594a", "#b32a20"], none: ["#9fb0b8", "#74868f"] };
const HEIGHT = { green: 34, yellow: 21, red: 9 };  // the colour is never the only sign
const PAGE = `<style>
:host{${LIGHT}display:block;min-height:100%;background:var(--bg);color:var(--ink);font:17px/1.45 Roboto,system-ui,-apple-system,"Segoe UI",sans-serif}
:host([dark]){${DARK}}*{box-sizing:border-box;min-width:0}[hidden]{display:none!important}h1,h2,p{margin:0}
.w{max-width:560px;margin:0 auto;padding:14px 20px 36px}
header{display:flex;align-items:center;gap:8px;min-height:48px;color:var(--soft)}header p{flex:1}
#menu{font:inherit;font-size:22px;width:48px;height:48px;margin-left:-12px;border:0;border-radius:24px;background:none;color:var(--ink);cursor:pointer}#menu:focus-visible{outline:3px solid var(--ink)}
#door{display:block;width:min(62vw,300px);margin:8px auto 22px}
.wave{animation:sway 6s ease-in-out infinite alternate}.wave.b{animation-duration:8s;animation-direction:alternate-reverse}@keyframes sway{from{transform:translateX(-26px)}to{transform:translateX(26px)}}
#door .stop{transition:stop-color .6s}
@media(prefers-reduced-motion:reduce){.wave{animation:none}}
.say{text-align:center}h1{font-size:clamp(31px,8.6vw,42px);line-height:1.1;font-weight:700;letter-spacing:-.02em;text-wrap:balance}
#reason{margin-top:10px;font-size:18px;color:var(--soft);text-wrap:balance}#tip{margin-top:14px;font-size:21px;line-height:1.3;font-weight:600;text-wrap:balance}#saves{margin-top:6px;color:var(--soft);text-wrap:balance}
.plan{background:var(--panel);border-radius:22px;padding:18px 18px 16px;margin-top:28px}
h2{font-size:17px;font-weight:600}.day+.day{margin-top:18px}.day svg{display:block;width:100%;height:58px;margin-top:4px;overflow:visible}.day text{font-size:13px;fill:var(--soft)}
.key{display:grid;gap:7px;margin-top:18px;font-size:15px;color:var(--soft)}.key span{display:flex;gap:10px;align-items:flex-end}.key i{width:14px;border-radius:3px;flex:none;margin-bottom:3px}
footer{margin-top:18px;text-align:center;font-size:14px;color:var(--soft)}
#busy{display:grid;gap:8px;justify-content:center;margin:-6px 0 18px}#busy span{background:var(--panel);border-radius:20px;padding:7px 16px;font-size:16px;text-align:center}#busy:empty{display:none}
#warn{background:#ffd76a;color:#2a2000;border-radius:14px;padding:10px 14px;margin:6px 0 12px;font-size:15px}
</style><div class="w"><header><button id="menu" aria-label="Odpri meni" hidden>☰</button><p>Pranje in sušenje</p></header><p id="warn" hidden></p>
<svg id="door" viewBox="0 0 300 300" aria-hidden="true"><defs><radialGradient id="g" cx=".38" cy=".3" r=".85"><stop class="stop" id="c1"/><stop class="stop" id="c2" offset="1"/></radialGradient><clipPath id="in"><circle cx="150" cy="150" r="106"/></clipPath></defs>
<circle cx="150" cy="150" r="146" fill="var(--rim)"/><circle cx="150" cy="150" r="138" fill="var(--rim2)"/><circle cx="150" cy="150" r="114" fill="var(--rim)"/><rect x="276" y="122" width="16" height="56" rx="8" fill="var(--soft)" opacity=".55"/>
<g clip-path="url(#in)"><rect x="40" y="40" width="220" height="220" fill="url(#g)"/><path class="wave b" d="M-10 176q32-20 64 0t64 0 64 0 64 0 64 0V270H-10z" fill="#fff" opacity=".2"/><path class="wave" d="M-10 196q32 18 64 0t64 0 64 0 64 0 64 0V270H-10z" fill="#fff" opacity=".26"/>
<g fill="none" stroke="#fff" stroke-width="3" opacity=".6"><circle cx="112" cy="150" r="9"/><circle cx="186" cy="138" r="13"/><circle cx="160" cy="166" r="6"/></g><path d="M74 118a88 88 0 0 1 56-54" fill="none" stroke="#fff" stroke-width="12" stroke-linecap="round" opacity=".5"/></g></svg>
<div id="busy" role="status"></div><div class="say" role="status"><h1 id="head">Trenutek …</h1><p id="reason"></p><p id="tip"></p><p id="saves"></p></div>
<div class="plan" id="plan" hidden><div class="day"><h2>Danes</h2><svg id="d0" role="img" aria-label="Barve po urah za danes"></svg></div><div class="day"><h2>Jutri</h2><svg id="d1" role="img" aria-label="Barve po urah za jutri"></svg></div>
<div class="key"><span>Barva pove, kdaj je dobro vklopiti stroj:</span><span><i style="height:17px;background:${COLORS.green[0]}"></i>Kar na polno, tudi oba stroja hkrati</span><span><i style="height:11px;background:${COLORS.yellow[0]}"></i>Lahko, en stroj naenkrat</span><span><i style="height:5px;background:${COLORS.red[0]}"></i>Raje počakaj</span></div></div>
<footer><p id="note"></p><p>To je samo nasvet. Zadnjo besedo imaš ti.</p></footer></div>`;

class Laundry extends HTMLElement {
  set hass(h) { this._hass = h; if (this.shadowRoot) this.toggleAttribute("dark", !!h.themes?.darkMode); }
  set narrow(v) { this._narrow = v; if (this.shadowRoot) this.$("menu").hidden = !v; }
  $(id) { return this.shadowRoot.getElementById(id); }

  connectedCallback() {
    if (!this.shadowRoot) this.attachShadow({ mode: "open" });
    this.shadowRoot.innerHTML = PAGE; this.toggleAttribute("dark", !!this._hass?.themes?.darkMode); this.$("menu").hidden = !this._narrow; this._color("none");
    this.$("menu").onclick = () => this.dispatchEvent(new CustomEvent("hass-toggle-menu", { bubbles: true, composed: true }));
    this._size = new ResizeObserver(() => this._bars()); this._size.observe(this);
    this._look = () => { if (!document.hidden) this._load(); }; document.addEventListener("visibilitychange", this._look);  // a phone shows the page again after hours
    this._timer = setInterval(() => this._load(), 60000); this._load();
  }
  disconnectedCallback() { clearInterval(this._timer); clearTimeout(this._wait); this._wait = null; this._size?.disconnect(); document.removeEventListener("visibilitychange", this._look); }

  async _load() {
    if (!this._hass) { this._wait ??= setTimeout(() => { this._wait = null; if (this.isConnected) this._load(); }, 300); return; }
    let late = false;
    try { this.data = await this._hass.callApi("GET", "battery_planner/laundry"); } catch (e) { late = true; }
    if (this.isConnected) this._paint(late);
  }

  _color(light) { const [a, b] = COLORS[light]; this.$("c1").style.stopColor = a; this.$("c2").style.stopColor = b; }

  _paint(late) {
    const d = this.data, w = this.$("warn");
    w.hidden = !late && !d?.price_only;
    w.textContent = late ? "Nasveta trenutno ni mogoče osvežiti." : "Podatkov o hiši trenutno ni. Barva upošteva samo ceno elektrike.";
    if (late) {  // an old light could be wrong by now
      this._color("none"); this.$("head").textContent = "Trenutno ne vem"; for (const id of ["reason", "tip", "saves"]) this.$(id).textContent = ""; this.$("busy").replaceChildren(); this.$("plan").hidden = true; return;
    }
    this._color(d.light); this.$("plan").hidden = false;
    for (const id of ["head", "reason", "tip", "saves"]) this.$(id).textContent = d.words[id];
    this.$("busy").replaceChildren(...d.words.busy.map((t) => { const e = document.createElement("span"); e.textContent = t; return e; }));
    this.$("note").textContent = d.basis;
    this._bars();
  }

  _bars() {
    const d = this.data; if (!d || this.$("plan").hidden) return;
    const today = d.time.slice(0, 10);
    for (const [id, mine] of [["d0", (t) => t.slice(0, 10) === today], ["d1", (t) => t.slice(0, 10) !== today]]) {
      const svg = this.$(id), W = svg.clientWidth || 320, X = (h) => (h / 24) * W, at = (t) => +t.slice(11, 13) + t.slice(14, 16) / 60, runs = [];
      svg.setAttribute("viewBox", `0 0 ${W} 58`);
      for (const [t, light] of d.starts.filter((x) => mine(x[0]))) { const h = at(t), last = runs.at(-1); if (last && last.light === light && Math.abs(last.to - h) < .01) last.to = h + .25; else runs.push({ light, from: h, to: h + .25 }); }
      let o = `<rect y="35" width="${W}" height="3" rx="1.5" fill="var(--track)"/>`;
      for (const r of runs) { const h = HEIGHT[r.light], x = X(r.from) + 1; o += `<rect x="${x}" y="${38 - h}" width="${Math.max(1.5, X(r.to) - x - 1)}" height="${h}" rx="3" fill="${COLORS[r.light][0]}"/>`; }
      for (const h of [0, 6, 12, 18, 24]) o += `<text x="${X(h)}" y="55" text-anchor="${h === 0 ? "start" : h === 24 ? "end" : "middle"}">${h}:00</text>`;
      if (id === "d0") { const x = X(at(d.time)); o += `<path d="M${x} 0V40" stroke="var(--ink)" stroke-width="2.5" stroke-linecap="round"/>`; }
      svg.innerHTML = o;
    }
  }
}
if (!customElements.get("battery-planner-laundry")) customElements.define("battery-planner-laundry", Laundry);
