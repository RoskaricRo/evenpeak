// Saved inverter settings: compare, save now, and put everything back. A part of the energy page, only for administrators.
const CSS = `
:host{display:block}*{box-sizing:border-box}h2{font-size:21px;line-height:1.2;font-weight:600;letter-spacing:-.01em;margin:0}p{margin:3px 0 0;color:var(--soft);font-size:15px}
label{display:block;margin-top:14px;color:var(--soft);font-size:14px}select{display:block;font:inherit;font-size:16px;min-height:44px;max-width:100%;margin-top:4px;padding:0 10px;color:var(--ink);background:var(--bg);border:1px solid var(--line);border-radius:10px}
.wide{overflow-x:auto}table{border-collapse:collapse;width:100%;max-width:760px;margin-top:12px}th,td{padding:7px 14px 7px 0;text-align:left;border-top:1px solid var(--line)}th{color:var(--soft);font-weight:400;font-size:14px;border:0}
button{font:inherit;color:var(--ink);background:none;border:1px solid var(--line);border-radius:22px;padding:0 18px;min-height:44px;cursor:pointer}button:disabled{opacity:.5;cursor:default}.go{background:var(--ink);color:var(--bg);border-color:var(--ink);font-weight:600}
:focus-visible{outline:3px solid var(--grid);outline-offset:2px}.end{display:flex;flex-wrap:wrap;gap:10px;margin-top:14px}.ask{border-left:4px solid var(--limit);padding-left:12px;margin-top:14px}.ask p{color:var(--ink)}`;
const el = (tag, attrs = {}, ...kids) => {
  const e = document.createElement(tag);
  for (const [k, v] of Object.entries(attrs)) if (k.startsWith("on")) e.addEventListener(k.slice(2), v); else if (typeof v === "boolean") e[k] = v; else e.setAttribute(k, v);
  e.append(...kids.flat()); return e;
};
const API = "battery_planner/saved", WHY = { "first-run": "first run", "before-control": "before Evenpeak took control", "by-hand": "saved by hand" };

class Saved extends HTMLElement {
  constructor() { super(); this.attachShadow({ mode: "open" }); this.root = el("div"); this.shadowRoot.append(el("style", {}, CSS), this.root); this.busy = false; this.sure = false; this.say = ""; this.file = ""; }
  // With each refresh of the page, but never while somebody decides
  async refresh() { if (this.busy || this.sure || this.shadowRoot.activeElement?.tagName === "SELECT") return; await this._load(); this._draw(); }

  async _load() {
    try { const r = await this.hass.callApi("GET", `${API}${this.file ? `?file=${encodeURIComponent(this.file)}` : ""}`); if (r.wrong) { this.say = r.wrong; this.file = ""; } else { this.data = r; this.file = r.file; } }
    catch (e) { this.say = "The saved settings could not be read."; }
  }
  _name(n) { const m = n.match(/(\d{4})-(\d\d)-(\d\d)-(\d\d)(\d\d)\d\d-([\w-]+)\.yaml/); return `${+m[3]}. ${+m[2]}. ${m[1]}, ${m[4]}:${m[5]}, ${WHY[m[6]]}`; }

  _draw() {
    const d = this.data; if (!d) { this.root.replaceChildren(el("h2", {}, "Saved inverter settings"), el("p", { role: "status" }, this.say)); return; }
    const ours = d.rows.filter((r) => r.button), hand = d.rows.length - ours.length, unit = (v, u) => (v == null ? "no value now" : `${v} ${u}`.trim());
    const pick = el("select", { disabled: this.busy, onchange: async (e) => { this.file = e.target.value; this.say = ""; await this._load(); this._draw(); } }, d.files.map((f) => el("option", { value: f, selected: f === d.file }, this._name(f))));
    this.root.replaceChildren(el("h2", {}, "Saved inverter settings"),
      el("p", {}, "All settings of the inverter are saved in a file at the first run, and again just before Evenpeak takes control. So you can always go back."),
      d.files.length ? el("label", {}, "Compare the inverter with the file from", pick) : el("p", {}, "Nothing is saved yet. This is done by itself when all settings have a value."),
      d.files.length && !d.rows.length ? el("p", {}, "The inverter has exactly these settings now.") : [],
      d.rows.length ? el("div", { class: "wide" }, el("table", {}, el("tr", {}, ["Setting", "Saved", "Now", "To go back"].map((t) => el("th", {}, t))),
        d.rows.map((r) => el("tr", {}, [r.name, unit(r.saved, r.unit), unit(r.now, r.unit), r.button ? "by button" : "by hand"].map((t) => el("td", {}, t)))))) : [],
      d.rows.length && !d.controls ? el("p", {}, "Evenpeak writes nothing in this working mode, so it can't put them back now. Differences are normal while another controller changes the inverter.") : [],
      this.sure ? this._ask(ours.length, hand) : el("div", { class: "end" },
        d.controls && d.files.length ? el("button", { type: "button", class: "go", disabled: this.busy || !ours.length, onclick: () => { this.sure = true; this.say = ""; this._draw(); this.shadowRoot.querySelector(".ask button").focus(); } }, "Put everything back") : [],
        el("button", { type: "button", disabled: this.busy, onclick: () => this._send({ save: true }) }, "Save the settings now")),
      el("p", { role: "status" }, this.busy ? "Please wait. This can take a minute." : this.say));
  }
  _ask(ours, hand) {
    return el("div", { class: "ask" }, el("p", {}, `This writes ${ours} ${ours === 1 ? "setting" : "settings"} to the inverter and stops control.${hand ? ` ${hand} other ${hand === 1 ? "setting is" : "settings are"} different too, and you have to change ${hand === 1 ? "it" : "them"} by hand.` : ""}`),
      el("div", { class: "end" }, el("button", { type: "button", class: "go", onclick: () => this._send({ put_back: this.file }) }, "Yes, put them back"), el("button", { type: "button", onclick: () => { this.sure = false; this._draw(); } }, "Cancel")));
  }
  async _send(body) {
    this.busy = true; this.sure = false; this._draw(); let say;
    try {
      const r = await this.hass.callApi("POST", API, body);
      say = r.wrong || (body.save ? "The settings are saved." : r.failed.length ? `Not everything worked: ${r.failed.join("; ")}` : "The settings are back, and control is stopped.");
      if (r.file) this.file = r.file;
    } catch (e) { say = "There was no answer. Please look at the inverter before you try again."; }
    this.busy = false; await this._load(); this.say = say; this._draw();
  }
}
if (!customElements.get("battery-planner-saved")) customElements.define("battery-planner-saved", Saved);
