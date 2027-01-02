// One page with a tab for each part. Only the open part is loaded and asks for data.
const TABS = [["plan", "Battery plan", "plan.js", "evenpeak-panel"], ["energy", "Energy view", "show.js", "evenpeak-show"], ["compare", "Compare", "compare.js", "evenpeak-compare"], ["pranje", "Pranje", "laundry.js", "evenpeak-laundry"]];
const PRICES = ["prices", "Prices", "prices.js", "evenpeak-prices"]; // no tab: opened from Energy view, Compare and Configure
const KEY = "evenpeak-tab";
const PAGE = `<style>
:host{display:block;min-height:100vh}
nav{position:sticky;top:0;z-index:5;display:flex;align-items:stretch;height:52px;padding:0 4px;background:var(--app-header-background-color,#fff);color:var(--app-header-text-color,#14202b);border-bottom:1px solid var(--divider-color,#dfe5ea);font:500 16px/1 Roboto,system-ui,-apple-system,"Segoe UI",sans-serif}
#menu{width:48px;flex:none;border:0;background:none;color:inherit;font-size:22px;cursor:pointer}#menu[hidden]{display:none}
a{display:flex;align-items:center;padding:3px 16px 0;color:inherit;text-decoration:none;white-space:nowrap;border-bottom:3px solid transparent;opacity:.75}
a[aria-current]{border-color:currentColor;opacity:1}a:hover{opacity:1}
a:focus-visible,#menu:focus-visible{outline:3px solid currentColor;outline-offset:-5px}
@media(max-width:480px){nav{font-size:15px;padding:0}#menu{width:42px}a{padding:3px 10px 0;flex:1;justify-content:center}}
@media(max-width:420px){nav{font-size:14px}#menu{width:38px}a{padding:3px 4px 0}}
p{padding:24px;margin:0;font:16px/1.5 system-ui,sans-serif}
</style><nav aria-label="Evenpeak"><button id="menu" aria-label="Open the menu" hidden>☰</button></nav><div id="page"></div>`;

const last = () => { try { return localStorage.getItem(KEY); } catch (e) { return null; } };

class App extends HTMLElement {
  constructor() {
    super(); this.attachShadow({ mode: "open" }).innerHTML = PAGE; this.$ = (id) => this.shadowRoot.getElementById(id);
    this.$("menu").onclick = () => this.dispatchEvent(new CustomEvent("hass-toggle-menu", { bubbles: true, composed: true }));
    this._links = TABS.map(([id, name]) => {
      const a = document.createElement("a"); a.href = `/evenpeak/${id}`; a.textContent = name;
      a.onclick = (e) => { if (e.ctrlKey || e.metaKey || e.shiftKey || e.button) return; e.preventDefault(); e.stopPropagation(); this._go(id); };
      this.shadowRoot.querySelector("nav").append(a); return a;
    });
  }
  set hass(v) { this._hass = v; if (this._page) this._page.hass = v; this._menu(); }
  set narrow(v) { this._narrow = v; this._menu(); }
  set route(v) { this._route = v; if (this.isConnected) this._show(); }
  connectedCallback() { this._show(); }

  _menu() { this.$("menu").hidden = !this._narrow && this._hass?.dockedSidebar !== "always_hidden"; }
  _go(id, replace = false) {
    history[replace ? "replaceState" : "pushState"](null, "", `/evenpeak/${id}`);
    window.dispatchEvent(new CustomEvent("location-changed", { detail: { replace } }));
  }

  async _show() {
    const asked = (this._route?.path ?? "").split("/")[1] ?? "", all = [...TABS, PRICES];
    let tab = all.find((t) => t[0] === asked);
    if (!tab) { tab = TABS.find((t) => t[0] === last()) ?? TABS[0]; if (!asked || this._route) this._go(tab[0], true); } // each browser opens its last tab
    if (this._open === tab[0]) return;
    this._open = tab[0];
    this._links.forEach((a, i) => (TABS[i] === tab ? a.setAttribute("aria-current", "page") : a.removeAttribute("aria-current")));
    if (tab !== PRICES) try { localStorage.setItem(KEY, tab[0]); } catch (e) { /* private window */ }
    this._page = null; this.$("page").replaceChildren();
    try { await import(`./${tab[2]}`); }
    catch (e) {
      if (this._open !== tab[0]) return;
      this._open = null; const p = document.createElement("p"); p.textContent = "This page could not be loaded. Please load it again."; this.$("page").replaceChildren(p); return;
    }
    if (this._open !== tab[0]) return; // another tab was opened while this one was loading
    const page = document.createElement(tab[3]); page.hass = this._hass; page.narrow = false; // the menu button is in the bar above
    this._page = page; this.$("page").append(page); window.scrollTo(0, 0);
  }
}
if (!customElements.get("evenpeak-app")) customElements.define("evenpeak-app", App);
