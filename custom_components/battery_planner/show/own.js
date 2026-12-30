// "Change the plan": extra power and battery charges that a person adds. It is a part of the Battery plan page and uses its colours.
const CSS = `
:host{display:block}*{box-sizing:border-box}[hidden]{display:none!important}
section{background:var(--card);border:1px solid var(--line);border-radius:10px;padding:16px;margin:14px 0}h2{font-size:17px;margin:0 0 4px}p{margin:0 0 10px;color:var(--muted)}
button,input,select{font:inherit;color:inherit}button{cursor:pointer;min-height:44px;padding:0 16px;border-radius:22px;border:1px solid var(--line);background:none}
:focus-visible{outline:3px solid var(--ours);outline-offset:2px}button:disabled{opacity:.5;cursor:default}
.pick{display:flex;gap:10px;flex-wrap:wrap}.pick button{font-weight:600}.pick button[aria-expanded=true]{border-color:var(--ink)}
.go{background:var(--ink);color:var(--card);border-color:var(--ink);font-weight:600}
form{margin-top:14px}.fields{display:grid;grid-template-columns:repeat(auto-fit,minmax(150px,1fr));gap:12px;margin-bottom:10px}label{color:var(--muted);font-size:14px}
input,select{display:block;width:100%;height:44px;margin-top:3px;padding:0 10px;border:1px solid var(--line);border-radius:8px;background:var(--bg);color:var(--ink);font-size:16px}
ul{list-style:none;margin:0 0 12px;padding:0}li{display:flex;align-items:center;justify-content:space-between;gap:12px;padding:8px 0;border-bottom:1px solid var(--line)}li b{display:block}li span{color:var(--muted);font-size:14px;display:block}
.end{display:flex;gap:10px;align-items:center;flex-wrap:wrap}.bad{color:var(--ink);border-left:4px solid var(--warn);padding-left:10px;margin:10px 0 0}`;
const el = (tag, attrs = {}, ...kids) => {
  const e = document.createElement(tag);
  for (const [k, v] of Object.entries(attrs)) if (k.startsWith("on")) e.addEventListener(k.slice(2), v); else if (typeof v === "boolean") e[k] = v; else e.setAttribute(k, v);
  e.append(...kids.flat()); return e;
};
const clock = (t) => t.slice(11, 16);
const LENGTHS = [.25, .5, 1, 1.5, 2, 3, 4, 5, 6, 8, 10, 12];
const long = (h) => (h < 1 ? `${h * 60} minutes` : `${h} ${h === 1 ? "hour" : "hours"}`);

class Own extends HTMLElement {
  constructor() { super(); this.attachShadow({ mode: "open" }); this.kind = ""; this.wrong = ""; this.busy = false; }
  get open() { return !!this.kind || this.busy; } // the page waits with its next refresh, so that nothing typed is lost
  show(data) { this.data = data; if (!this.open) this._draw(); }

  _when(t) { const day = t.slice(0, 10), today = this.data.own.time.slice(0, 10); return day === today ? "" : new Date(day + "T12:00:00Z").toLocaleDateString("en-GB", { weekday: "short", timeZone: "UTC" }) + " "; }

  _item(c) {
    const load = c.kind === "load", from = this._when(c.start) + clock(c.start), to = (c.end.slice(0, 10) === c.start.slice(0, 10) ? "" : this._when(c.end)) + clock(c.end);
    const more = [];
    if (!load && c.reaches != null) more.push(c.reaches < c.amount - 1 ? `The plan reaches only ${Math.round(c.reaches)} %. Give it more time.` : `The plan reaches ${Math.round(c.reaches)} %.`);
    if (c.raises_peak) more.push(`Grid power goes up to ${(c.grid_w / 1000).toFixed(1)} kW. That is a new highest value for this month, so the network power charge gets higher.`);
    const what = load ? `Extra power, ${c.amount} W` : `Battery charge to ${c.amount} %`;
    return el("li", {}, el("div", {}, el("b", {}, what), el("span", {}, `${from} to ${to}`), more.map((t) => el("span", {}, t))),
      el("button", { type: "button", "aria-label": `Remove: ${what}, ${from} to ${to}`, disabled: this.busy, onclick: () => this._send({ remove: c.id }) }, "Remove"));
  }

  _form() {
    const load = this.kind === "load", starts = (this.data.plan || []).map((p) => p.start).slice(1);
    const start = el("select", { name: "start" }, el("option", { value: "" }, "Now"), starts.map((t) => el("option", { value: t }, this._when(t) + clock(t))));
    const hours = el("select", { name: "hours" }, LENGTHS.map((h) => el("option", { value: h }, long(h)))); hours.value = load ? 4 : 2;
    const amount = load ? el("input", { name: "watts", type: "number", min: 50, max: 20000, step: 50, inputmode: "numeric", value: 1500, required: true })
      : el("select", { name: "target" }, [100, 90, 80, 70, 60, 50, 40, 30].map((v) => el("option", { value: v }, `${v} %`)));
    return el("form", { onsubmit: (e) => { e.preventDefault(); this._send({ add: { kind: this.kind, start: start.value, hours: hours.value, [amount.name]: amount.value } }); } },
      el("div", { class: "fields" }, el("label", {}, "Start", start), el("label", {}, "How long", hours), el("label", {}, load ? "Extra power, W" : "Charge to", amount)),
      el("p", {}, load ? "Enter the average power. An oven or a stove switches on and off, so its average is often about half of what the label says."
        : "The battery charges from the sun and the grid, also at an expensive time, and never over your grid limit. It is not used again until the end of this time."),
      el("div", { class: "end" }, el("button", { class: "go", disabled: this.busy }, this.busy ? "Calculating the plan…" : "Add to the plan"),
        el("button", { type: "button", disabled: this.busy, onclick: () => { this.kind = this.wrong = ""; this._draw(); } }, "Cancel")));
  }

  _draw() {
    const { items, controls } = this.data.own;
    const pick = (kind, text) => el("button", { type: "button", "aria-expanded": String(this.kind === kind), disabled: this.busy, onclick: () => { this.kind = this.kind === kind ? "" : kind; this.wrong = ""; this._draw(); this.shadowRoot.querySelector("form select")?.focus(); } }, text);
    this.shadowRoot.replaceChildren(el("style", {}, CSS), el("section", {}, el("h2", {}, "Change the plan"),
      el("p", {}, "Tell the plan what it cannot know, for example a long time of cooking. " + (controls ? "Evenpeak controls the battery now, so a charge that you add here really charges it." : "This changes only our plan. The real battery is still controlled by Copilot, so nothing is sent to the inverter.")),
      items.length ? el("ul", {}, items.map((c) => this._item(c))) : [],
      el("div", { class: "pick" }, pick("load", "+ Extra power"), pick("charge", "+ Charge the battery")),
      this.kind ? this._form() : [], el("p", { class: "bad", role: "alert", hidden: !this.wrong }, this.wrong)));
  }

  async _send(body) {
    if (this.busy) return;
    const form = this.shadowRoot.querySelector("form"), typed = form ? [...new FormData(form)] : [];
    this.busy = true; this.wrong = ""; this._draw(); this._put(typed);
    try { this.wrong = (await this.send(body)).wrong; } catch (e) { this.wrong = "This was not saved. Is Evenpeak running?"; }
    this.busy = false;
    if (!this.wrong && body.add) this.kind = "";
    this._draw(); if (this.kind) this._put(typed);
    if (!this.wrong) this.dispatchEvent(new CustomEvent("changed"));
  }
  _put(typed) { const f = this.shadowRoot.querySelector("form"); if (f) for (const [k, v] of typed) if (f.elements[k]) f.elements[k].value = v; }
}
if (!customElements.get("battery-planner-own")) customElements.define("battery-planner-own", Own);
