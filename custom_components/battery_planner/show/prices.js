// The page for the price lists. Save writes them into settings.yaml; nothing else is changed.
const LIGHT = "--bg:#f2f4f6;--ink:#14202b;--soft:#586673;--line:#dfe5ea;--card:#fff;--blue:#2462c9;--on:#fff;--red:#b3261e;--now:#e4eefc;color-scheme:light;";
const DARK = "--bg:#0f1317;--ink:#eef2f5;--soft:#a3b0bb;--line:#2f3a44;--card:#171d23;--blue:#8ab4f8;--on:#0f1317;--red:#ff9d94;--now:#1d2b3f;color-scheme:dark;";
const MONTHS = ["January", "February", "March", "April", "May", "June", "July", "August", "September", "October", "November", "December"];
const PAGE = `<style>
:host{${LIGHT}display:block;min-height:100%;background:var(--bg);color:var(--ink);font:16px/1.45 Roboto,system-ui,-apple-system,"Segoe UI",sans-serif;font-variant-numeric:tabular-nums}
:host([dark]){${DARK}}*{box-sizing:border-box;min-width:0}[hidden]{display:none!important}h1,p{margin:0}
main{max-width:720px;margin:0 auto;padding:12px 16px 120px}
header{display:flex;align-items:center;gap:4px;margin-left:-10px}h1{font-size:24px;font-weight:600}.lead{color:var(--soft);margin:4px 0 18px}
button,input,select{font:inherit;color:inherit}button{cursor:pointer;background:none;border:0;border-radius:10px;min-height:44px;padding:0 12px}
:focus-visible{outline:3px solid var(--blue);outline-offset:1px}
input,select{height:42px;border:1px solid var(--line);border-radius:9px;background:var(--card);padding:0 9px;width:100%}input[aria-invalid=true]{border:2px solid var(--red)}
.icon{width:44px;padding:0;font-size:21px;color:var(--soft);flex:none}
.card{background:var(--card);border-radius:14px;padding:14px 16px 10px;margin-bottom:16px}
.top{display:flex;align-items:center;gap:8px}.top input{font-size:18px;font-weight:600;border-color:transparent;padding:0 8px;margin-left:-9px}.top input:hover,.top input:focus{border-color:var(--line)}
.tag,.sure{flex:none}.tag{background:var(--now);color:var(--blue);border-radius:12px;padding:2px 10px;font-size:14px;white-space:nowrap}
.meta{display:grid;grid-template-columns:1fr 1fr 92px;gap:10px;margin:8px 0 4px}.meta label,.meta fieldset{display:block;font-size:14px;color:var(--soft)}fieldset{border:0;margin:0;padding:0}legend{padding:0}.meta input,.meta select{color:var(--ink);font-size:16px}
.pair{display:grid;grid-template-columns:58px 1fr;gap:6px}.check{display:flex;align-items:center;gap:8px;min-height:44px;width:fit-content}.check input{width:20px;height:20px}
.bar{display:flex;justify-content:space-between;align-items:center;flex-wrap:wrap;border-bottom:1px solid var(--line);margin-bottom:8px;padding-bottom:4px}
.seg{display:flex;background:var(--bg);border-radius:20px;padding:2px}.seg button{min-height:40px;border-radius:18px;font-size:14px;color:var(--soft)}.seg button[aria-pressed=true]{background:var(--card);color:var(--ink);font-weight:600}
.row{display:grid;grid-template-columns:minmax(150px,1.3fr) 1fr 1fr 44px;gap:10px;align-items:center;padding:4px 8px;margin:0 -8px;border-radius:10px}.row.now{background:var(--now)}.head{color:var(--soft);font-size:14px}
.time{display:flex;align-items:center;gap:8px;white-space:nowrap}.time select{width:86px;flex:none;padding:0 4px}.time b{font-weight:400;width:86px;flex:none;padding-left:9px}.time i{font-style:normal;color:var(--soft)}
.add{color:var(--blue);padding:0 8px;margin-left:-8px}.wide{display:block;width:100%;border:1px dashed var(--soft);min-height:52px}
.gross{padding-left:10px}.sure{display:flex;align-items:center;gap:4px;font-size:15px;white-space:nowrap}.sure .yes{color:var(--red);font-weight:600}
.foot{position:sticky;bottom:0;background:var(--card);border-top:1px solid var(--line);padding:10px 16px}.foot div{max-width:688px;margin:0 auto;display:flex;gap:12px;align-items:center;justify-content:flex-end;flex-wrap:wrap}
.foot p{flex:1 1 220px;font-size:15px}.foot p.bad{color:var(--red)}.save{background:var(--blue);color:var(--on);border-radius:24px;padding:0 30px;min-height:48px;font-weight:600}.save:disabled{opacity:.45;cursor:default}
@media(max-width:520px){main{padding-inline:10px}.meta{grid-template-columns:1fr 1fr}.meta .vat{grid-column:1/3}.row{grid-template-columns:134px 1fr 1fr 32px;gap:6px}.row .icon{width:32px}.time{gap:3px}.time select,.time b{width:59px;padding:0 0 0 3px;font-size:15px}select{appearance:none}.row input{padding:0 6px}.tag{display:none}}
</style><main><header><button class="icon" id="menu" aria-label="Open the menu" hidden>☰</button><button class="icon" id="back" aria-label="Back">←</button><h1>Prices</h1></header>
<p class="lead">EUR per kWh from your energy supplier. Import is what you pay, export is what you get for energy sent to the grid. Network charges are added by the program, so leave them out.</p>
<div id="lists"></div><button class="add wide" id="new">+ Add a price list</button></main>
<div class="foot"><div><p id="say" role="status"></p><button id="undo" hidden>Discard changes</button><button class="save" id="save" disabled>Save</button></div></div>`;

const el = (tag, attrs = {}, ...kids) => {
  const e = document.createElement(tag);
  for (const [k, v] of Object.entries(attrs)) if (k.startsWith("on")) e.addEventListener(k.slice(2), v); else if (typeof v === "boolean") e[k] = v; else e.setAttribute(k, v);
  e.append(...kids); return e;
};
const two = (n) => String(n).padStart(2, "0"), clock = (m) => `${two(Math.floor(m / 60))}:${two(m % 60)}`, minutes = (t) => { const [h, m] = t.split(":"); return h * 60 + +m; };
const number = (t) => { const s = String(t).trim().replace(",", "."); return /^-?\d*\.?\d+$/.test(s) ? Number(s) : NaN; };
const iso = (d) => `${d.getFullYear()}-${two(d.getMonth() + 1)}-${two(d.getDate())}`;
const choice = (options, value, label, change) => {
  const s = el("select", { "aria-label": label, onchange: (e) => change(e.target.value) }, ...options.map(([v, t]) => el("option", { value: v }, t))); s.value = value; return s;
};

class Prices extends HTMLElement {
  set hass(h) { this._hass = h; if (this.shadowRoot) this.toggleAttribute("dark", !!h.themes?.darkMode); if (this.shadowRoot && !this.data && !this._busy) this._load(); }
  set narrow(v) { this._narrow = v; if (this.shadowRoot) this.$("menu").hidden = !v; }
  $(id) { return this.shadowRoot.getElementById(id); }

  connectedCallback() {
    if (this.shadowRoot) { if (!this.changed) this._load(); return; }
    this.attachShadow({ mode: "open" }).innerHTML = PAGE; this.toggleAttribute("dark", !!this._hass?.themes?.darkMode); this.$("menu").hidden = !this._narrow;
    this.$("menu").onclick = () => this.dispatchEvent(new CustomEvent("hass-toggle-menu", { bubbles: true, composed: true }));
    this.$("back").onclick = () => history.back();
    this.$("new").onclick = () => this._new(); this.$("save").onclick = () => this._save(); this.$("undo").onclick = () => this._load();
    this._load();
  }

  async _load() {
    if (!this._hass) return;
    this._busy = true;
    try {
      const d = await this._hass.callApi("GET", "battery_planner/prices"); this.data = d;
      // Each row keeps its start; its end is always the start of the next row, so no hour can be forgotten or doubled
      this.lists = d.lists.map((p) => ({ ...p, times: p.times.map((t) => ({ start: minutes(t.from), import: String(t.import), export: String(t.export) })), vat_percent: String(p.vat_percent) }));
      this.changed = false; this._draw(); this._say("");
    } catch (e) { this._say("The prices can't be read now. Is Evenpeak running?", true); }
    this._busy = false;
  }

  _say(text, bad = false) { const p = this.$("say"); p.textContent = text; p.className = bad ? "bad" : ""; }
  _mark() { this.changed = true; this._buttons(); this._say("Not saved yet."); for (const e of this.shadowRoot.querySelectorAll(".now")) e.classList.remove("now"); for (const e of this.shadowRoot.querySelectorAll(".tag")) e.remove(); }
  _buttons() { this.$("save").disabled = !this.changed; this.$("undo").hidden = !this.changed; }
  _edit(change) { change(); this._mark(); this._draw(); }

  _new() {
    const from = new Date(), to = new Date(from.getFullYear() + 1, from.getMonth(), from.getDate() - 1), old = this.lists?.[this.data.used] ?? this.lists?.[0]; if (!old) return;
    this._edit(() => this.lists.push({ name: "New price list", from: iso(from), to: iso(to), vat_percent: old.vat_percent, times: old.times.map((t) => ({ ...t })) }));
    const cards = this.shadowRoot.querySelectorAll(".card"), last = cards[cards.length - 1]; last.scrollIntoView({ block: "start" }); last.querySelector("input").select();
  }

  _draw() {
    const now = minutes(this.data.now);
    this.$("lists").replaceChildren(...this.lists.map((p, i) => this._card(p, i, !this.changed && i === this.data.used ? now : -1))); this._buttons();
  }

  _field(p, key, label, small = false) {
    const good = (v) => { const n = number(v); return key === "vat_percent" ? n >= 0 && n <= 100 : Math.abs(n) <= 2; };
    const e = el("input", { "aria-label": label, inputmode: "decimal", autocomplete: "off", value: p[key], "aria-invalid": String(!good(p[key])) });
    e.addEventListener("input", () => { p[key] = e.value; e.setAttribute("aria-invalid", String(!good(e.value))); this._mark(); });
    return e;
  }

  _card(p, i, now) {
    const yearly = p.from.length === 5, date = (key, label) => {
      if (!yearly) return el("label", {}, label, el("input", { type: "date", value: p[key], onchange: (e) => { if (e.target.value) { p[key] = e.target.value; this._mark(); } } }));
      const [m, d] = p[key].split("-").map(Number), last = [31, 29, 31, 30, 31, 30, 31, 31, 30, 31, 30, 31][m - 1];
      const set = (month, day) => this._edit(() => { p[key] = `${two(month)}-${two(Math.min(day, [31, 29, 31, 30, 31, 30, 31, 31, 30, 31, 30, 31][month - 1]))}`; });
      return el("fieldset", {}, el("legend", {}, label), el("div", { class: "pair" },
        choice(Array.from({ length: last }, (_, k) => [k + 1, k + 1]), d, `${label}, day`, (v) => set(m, +v)),
        choice(MONTHS.map((t, k) => [k + 1, t]), m, `${label}, month`, (v) => set(+v, d))));
    };
    const repeat = (on) => this._edit(() => {
      if (on) { p.from = p.from.slice(5); p.to = p.to.slice(5); return; }
      const y = new Date().getFullYear(), over = p.from > p.to, started = iso(new Date()).slice(5) >= p.from;  // a winter list goes over New Year
      const a = over && !started ? y - 1 : y, end = over ? a + 1 : a, leap = (t, year) => t === "02-29" && new Date(year, 1, 29).getMonth() !== 1 ? "02-28" : t;
      p.from = `${a}-${leap(p.from, a)}`; p.to = `${end}-${leap(p.to, end)}`;
    });
    const bin = el("button", { class: "icon", "aria-label": `Delete ${p.name}`, onclick: () => {
      const keep = el("button", { onclick: () => this._draw() }, "Keep");
      bin.replaceWith(el("span", { class: "sure" }, "Delete?", el("button", { class: "yes", onclick: () => this._edit(() => this.lists.splice(i, 1)) }, "Yes"), keep)); keep.focus();
    } }, "🗑");
    const name = el("input", { "aria-label": "Name", maxlength: "60", value: p.name, oninput: (e) => { p.name = e.target.value; this._mark(); } });
    const vat = (on) => el("button", { "aria-pressed": String(!!p.gross === on), onclick: () => { p.gross = on; this._draw(); } }, on ? "with VAT" : "without VAT");
    return el("section", { class: "card" },
      el("div", { class: "top" }, name, ...(now >= 0 ? [el("span", { class: "tag" }, "used today")] : []), bin),
      el("div", { class: "meta" }, date("from", "First day"), date("to", "Last day"), el("label", { class: "vat" }, "VAT, %", this._field(p, "vat_percent", "VAT, %"))),
      el("div", { class: "bar" }, el("label", { class: "check" }, el("input", { type: "checkbox", checked: yearly, onchange: (e) => repeat(e.target.checked) }), "Every year"), el("div", { class: "seg", role: "group", "aria-label": "Show the import price" }, vat(false), vat(true))),
      el("div", { class: "row head" }, el("span", {}, "Time"), el("span", {}, "Import"), el("span", {}, "Export"), el("span")),
      ...p.times.map((t, k) => this._row(p, t, k, now)),
      el("button", { class: "add", onclick: () => this._split(p) }, "+ Add a time"));
  }

  _row(p, t, k, now) {
    const end = p.times[k + 1]?.start ?? 1440, before = p.times[k - 1]?.start, range = [];
    for (let m = before + 15; m < end; m += 15) range.push([m, clock(m)]);
    const start = k ? choice(range, t.start, `Starts at, line ${k + 1}`, (v) => this._edit(() => { t.start = +v; })) : el("b", {}, "00:00");
    const gross = number(t.import) * (1 + number(p.vat_percent) / 100);
    return el("div", { class: now >= t.start && now < end ? "row now" : "row" },
      el("div", { class: "time" }, start, el("i", {}, "–"), el("span", {}, clock(end))),
      p.gross ? el("span", { class: "gross" }, Number.isFinite(gross) ? gross.toFixed(4) : "?") : this._field(t, "import", `Import from ${clock(t.start)}`), this._field(t, "export", `Export from ${clock(t.start)}`),
      k ? el("button", { class: "icon", "aria-label": `Remove the time from ${clock(t.start)}`, onclick: () => this._edit(() => p.times.splice(k, 1)) }, "×") : el("span"));
  }

  _split(p) {  // the longest part of the day becomes two
    const ends = p.times.map((t, k) => (p.times[k + 1]?.start ?? 1440) - t.start), k = ends.indexOf(Math.max(...ends)); if (ends[k] < 30) return;
    this._edit(() => p.times.splice(k + 1, 0, { ...p.times[k], start: p.times[k].start + Math.floor(ends[k] / 30) * 15 }));
  }

  async _save() {
    if (this.shadowRoot.querySelector("[aria-invalid=true]")) { this._say("Correct the fields with a red border first. Prices are in EUR per kWh, for example 0.1299.", true); return; }
    const lists = this.lists.map((p) => ({ name: p.name, from: p.from, to: p.to, vat_percent: number(p.vat_percent), times: p.times.map((t, k) => ({ from: clock(t.start), to: clock(p.times[k + 1]?.start ?? 1440), import: number(t.import), export: number(t.export) })) }));
    this.$("save").disabled = true; this._say("Saving …");
    try {
      const { wrong } = await this._hass.callApi("POST", "battery_planner/prices", { lists });
      if (wrong) { this._say(`Not saved. ${wrong}.`, true); this._buttons(); return; }
      await this._load(); this._say("Saved. The plan now uses these prices.");
    } catch (e) { this._say("Not saved, because Home Assistant did not answer.", true); this._buttons(); }
  }
}
if (!customElements.get("battery-planner-prices")) customElements.define("battery-planner-prices", Prices);
