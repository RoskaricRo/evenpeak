// The first file that Home Assistant loads. It asks which page files are there now, and loads those.
// Keep it small and stable: a page that is open keeps it until it is loaded again.
class Start extends HTMLElement {
  set hass(v) { this._hass = v; if (this._app) this._app.hass = v; else this._load(); }
  set narrow(v) { this._narrow = v; if (this._app) this._app.narrow = v; }
  set route(v) { this._route = v; if (this._app) this._app.route = v; }
  set panel(v) { this._panel = v; }
  connectedCallback() { this._load(); }

  async _load() {
    if (this._busy || this._app || !this._hass || !this.isConnected) return;
    const old = this._panel?.config?.tab;
    if (old) { history.replaceState(null, "", `/evenpeak/${old}`); window.dispatchEvent(new CustomEvent("location-changed", { detail: { replace: true } })); return; }
    this._busy = true;
    try {
      const { mark } = await this._hass.callApi("GET", "evenpeak/page");
      await import(`/evenpeak_page/${mark}/app.js`);
      const app = document.createElement("evenpeak-app");
      Object.assign(app, { hass: this._hass, narrow: this._narrow, route: this._route });
      this._app = app; this.replaceChildren(app);
    } catch (e) {
      console.warn("Evenpeak: the page could not be loaded.", e);
      const p = document.createElement("p"); p.style.cssText = "padding:24px;font:16px system-ui,sans-serif"; p.textContent = "Evenpeak does not answer. The page tries again by itself.";
      this.replaceChildren(p); setTimeout(() => this._load(), 10000);
    }
    this._busy = false;
  }
}
if (!customElements.get("evenpeak-start")) customElements.define("evenpeak-start", Start);
