// "Did it obey?" and the button "Something is wrong". A part of the energy page, and it uses its colours.
const CSS = `
:host{display:block}*{box-sizing:border-box}[hidden]{display:none!important}h2{font-size:21px;line-height:1.2;font-weight:600;letter-spacing:-.01em;margin:0}h3{font-size:16px;margin:22px 0 0}p{margin:3px 0 0;color:var(--soft);font-size:15px}
.strip{display:grid;grid-template-columns:repeat(96,minmax(0,1fr));gap:1px;margin-top:14px}.strip i{height:30px;border-radius:2px;background:var(--line)}.hours{display:flex;justify-content:space-between;color:var(--soft);font-size:13px;margin-top:4px}
.ok{background:var(--bat)!important}.plan{background:var(--use)!important}.inverter{background:var(--limit)!important}.writing{background:var(--grid)!important}.readings{background:var(--sun)!important}
.key{display:flex;flex-wrap:wrap;gap:4px 18px;font-size:14px;color:var(--soft);margin-top:10px}.key i{display:inline-block;width:12px;height:12px;border-radius:4px;margin-right:6px;vertical-align:-1px;background:var(--line)}
ul{list-style:none;margin:10px 0 0;padding:0}li{padding:7px 0;border-top:1px solid var(--line)}li b{font-weight:600}.file{display:flex;flex-wrap:wrap;align-items:center;justify-content:space-between;gap:6px 14px;max-width:640px}
button,.get{font:inherit;color:var(--ink);background:none;border:1px solid var(--line);border-radius:22px;padding:0 18px;min-height:44px;cursor:pointer}button:disabled{opacity:.5;cursor:default}.go{background:var(--ink);color:var(--bg);border-color:var(--ink);font-weight:600}
:focus-visible{outline:3px solid var(--grid);outline-offset:2px}.end{display:flex;flex-wrap:wrap;gap:10px;margin-top:12px}label{display:block;margin-top:12px}
textarea{display:block;width:100%;max-width:640px;min-height:84px;margin-top:6px;padding:10px 12px;font:inherit;font-size:16px;color:var(--ink);background:var(--bg);border:1px solid var(--line);border-radius:10px;resize:vertical}`;
const el = (tag, attrs = {}, ...kids) => {
  const e = document.createElement(tag);
  for (const [k, v] of Object.entries(attrs)) if (k.startsWith("on")) e.addEventListener(k.slice(2), v); else if (typeof v === "boolean") e[k] = v; else e.setAttribute(k, v);
  e.append(...kids.flat()); return e;
};
const NAMES = { ok: "Everything as it should be", plan: "Worked well, but house use or sun was not as expected", inverter: "Inverter or battery: did not do what is set", writing: "Writing: the setting is not in the inverter", readings: "Readings: missing or wrong" };
const API = "evenpeak/reports", clock = (t) => t.slice(11, 16);

class Box extends HTMLElement {
  constructor() {
    super(); this.attachShadow({ mode: "open" }); this.view = el("div"); this.ask = el("div");
    this.shadowRoot.append(el("style", {}, CSS), this.view, this.ask); this.form = false; this.busy = false; this.say = "";
  }
  // The strip is drawn again each minute; the form only when something in it changed, so that nothing typed is lost
  show(data, now) { this.data = data; this.now = now; this._strip(); if (!this.form && !this.busy) this._form(); }

  _strip() {
    const { checks, controls } = this.data, end = Math.floor(new Date(this.now).getTime() / 900000), cells = Array.from({ length: 96 }, () => el("i"));
    for (const [t, where, what, judged] of checks) {
      const at = 96 + Math.floor(new Date(t).getTime() / 900000) - end; if (!cells[at]) continue;
      cells[at].className = where; cells[at].title = `${clock(t)} ${NAMES[where]}${what ? `. ${what}` : judged ? "" : ". The inverter was not checked"}`;
    }
    const count = (k) => checks.filter((c) => c[1] === k).length, bad = checks.filter((c) => c[1] !== "ok" && c[1] !== "plan").reverse(), hours = [24, 18, 12, 6].map((h) => clock(this._ago(h)));
    this.view.replaceChildren(el("h2", {}, "Did it obey?"),
      el("p", {}, `Each quarter hour of the last 24 hours. ${controls ? "" : "Evenpeak writes nothing now, so the inverter is checked against the settings that another controller gave it."}`),
      el("div", { class: "strip", role: "img", "aria-label": checks.length ? Object.keys(NAMES).map((k) => `${NAMES[k]}: ${count(k)}`).join(". ") : "Nothing checked yet" }, cells), el("div", { class: "hours" }, hours.map((h) => el("span", {}, h)), el("span", {}, "now")),
      el("div", { class: "key" }, Object.keys(NAMES).filter((k) => k === "ok" || count(k)).map((k) => el("span", {}, el("i", { class: k }), `${NAMES[k]} (${count(k)})`)), checks.length < 96 ? el("span", {}, el("i"), "Not checked") : []),
      bad.length ? el("ul", {}, bad.slice(0, 4).map((c) => el("li", {}, el("b", {}, `${clock(c[0])} `), c[2]))) : [],
      bad.length > 4 ? el("p", {}, `And ${bad.length - 4} more. All are in the report.`) : []);
  }
  _ago(h) { // the same clock as the server, whatever the browser's time zone is
    const zone = this.now.match(/([+-])(\d\d):(\d\d)$/), shift = zone ? (zone[1] === "-" ? -1 : 1) * (+zone[2] * 60 + +zone[3]) : 0;
    return new Date(Math.floor(new Date(this.now).getTime() / 900000) * 900000 - h * 3600000 + shift * 60000).toISOString();
  }

  _form() {
    const typed = this.shadowRoot.querySelector("textarea")?.value ?? "", last = this.data.reports;
    this.ask.replaceChildren(el("h3", {}, "Is something wrong?"), el("p", {}, "This saves one file with the last hours: readings, plans, settings and errors. It changes nothing."),
      this.form ? el("form", { onsubmit: (e) => { e.preventDefault(); this._save(); } },
        el("label", {}, "What did you see? You can leave this empty.", el("textarea", { maxlength: 500, placeholder: "For example: the battery did not charge", disabled: this.busy })),
        el("div", { class: "end" }, el("button", { class: "go", disabled: this.busy }, this.busy ? "Saving…" : "Save the report"), el("button", { type: "button", disabled: this.busy, onclick: () => { this.form = false; this._form(); } }, "Cancel")))
        : el("div", { class: "end" }, el("button", { type: "button", class: "go", onclick: () => { this.form = true; this.say = ""; this._form(); this.shadowRoot.querySelector("textarea").focus(); } }, "Something is wrong")),
      el("p", { role: "status" }, this.say),
      last.length ? el("ul", {}, last.map((n) => el("li", { class: "file" }, this._name(n), this.admin ? el("button", { type: "button", "aria-label": `Download the report of ${this._name(n)}`, onclick: () => this._get(n) }, "Download") : []))) : [],
      last.length ? el("p", {}, "The files are in /config/evenpeak/reports. They show when somebody was at home, so do not put them in a public place.") : []);
    const box = this.shadowRoot.querySelector("textarea"); if (box) box.value = typed;
  }
  _name(n) { const m = n.match(/(\d{4})-(\d\d)-(\d\d)-(\d\d)(\d\d)\d\d-(by-\w+)/); return `${+m[3]}. ${+m[2]}. ${m[1]}, ${m[4]}:${m[5]}, ${m[6] === "by-hand" ? "saved by a person" : "saved by itself"}`; }

  async _save() {
    const words = this.shadowRoot.querySelector("textarea").value; this.busy = true; this._form(); let wrong;
    try { const r = await this.hass.callApi("POST", API, { words }); wrong = r.wrong; if (!wrong) this.data = { ...this.data, reports: [r.name, ...this.data.reports.filter((n) => n !== r.name)].slice(0, 5) }; } catch (e) { wrong = "The report was not saved. Is Evenpeak running?"; }
    this.busy = false; this.say = wrong || "The report is saved."; if (!wrong) this.form = false; this._form();
  }
  async _get(n) { // Home Assistant gives an address that works for a short time without a login
    try { const { path } = await this.hass.callWS({ type: "auth/sign_path", path: `/api/${API}/${n}` }); const a = el("a", { href: path, download: n }); this.shadowRoot.append(a); a.click(); a.remove(); }
    catch (e) { this.say = "The download did not start. You can copy the file from /config/evenpeak/reports."; this._form(); }
  }
}
if (!customElements.get("evenpeak-box")) customElements.define("evenpeak-box", Box);
