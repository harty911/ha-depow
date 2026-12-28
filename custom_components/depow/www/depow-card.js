/**
 * Depow card: charger state (drawn), power, actual current and its setpoint.
 *
 * A dashboard card is a Web Component, a custom HTML element. HA gives it:
 * - setConfig(config): the card's YAML, once;
 * - hass = ...: all the states, again each time anything changes in HA.
 */

const LABELS = {
  en: { actual: "Actual", setpoint: "Setpoint", missing: "No Depow charger found" },
  fr: { actual: "Réel", setpoint: "Consigne", missing: "Aucune borne Depow trouvée" },
};

// How each status (see STATUSES in api.py) is drawn. Others: unplugged.
const DRAWINGS = {
  working: "plugged charging",
  idleins: "plugged",
  wait: "plugged",
  pause: "plugged",
  stop: "plugged",
  errorpause: "plugged error",
};

const TEMPLATE = `
  <style>
    ha-card { padding: 16px; }
    .scene { display: flex; align-items: center; gap: 8px; cursor: pointer; --color: var(--disabled-text-color, #bdbdbd); }
    .scene ha-icon { --mdc-icon-size: 44px; color: var(--color); }
    .plugged { --color: var(--primary-color); }
    .charging { --color: var(--success-color, #43a047); }
    .error { --color: var(--error-color, #db4437); }
    .cable { flex: 1; height: 4px; border-radius: 2px; opacity: 0.35;
      background: repeating-linear-gradient(90deg, var(--color) 0 4px, transparent 4px 12px); }
    .plugged .cable { opacity: 1; background: var(--color); }
    .charging .cable { background: repeating-linear-gradient(90deg, var(--color) 0 12px, transparent 12px 20px);
      background-size: 20px 100%; animation: flow 0.6s linear infinite; }
    @keyframes flow { to { background-position: 20px 0; } }
    @media (prefers-reduced-motion: reduce) { .charging .cable { animation: none; } }
    .summary { display: flex; align-items: baseline; justify-content: space-between; gap: 12px; margin: 12px 0; }
    .status { font-size: 1.1em; color: var(--primary-text-color); }
    .power { font-size: 2em; white-space: nowrap; color: var(--primary-text-color); }
    .currents { display: flex; justify-content: space-between; align-items: flex-end; }
    .label { font-size: 0.85em; color: var(--secondary-text-color); }
    .value { font-size: 1.3em; line-height: 36px; color: var(--primary-text-color); }
    .setpoint { display: flex; align-items: center; gap: 8px; }
    .setpoint .value { min-width: 3em; text-align: center; }
    .right .label { text-align: center; }
    button { width: 36px; height: 36px; border: none; border-radius: 50%; font-size: 1.3em; cursor: pointer;
      color: var(--primary-text-color); background: var(--secondary-background-color); }
    button:disabled { opacity: 0.4; cursor: default; }
  </style>
  <ha-card>
    <div class="scene">
      <ha-icon icon="mdi:ev-station"></ha-icon>
      <div class="cable"></div>
      <ha-icon icon="mdi:car-electric"></ha-icon>
    </div>
    <div class="summary"><div class="status"></div><div class="power"></div></div>
    <div class="currents">
      <div><div class="label actual-label"></div><div class="value actual"></div></div>
      <div class="right">
        <div class="label setpoint-label"></div>
        <div class="setpoint">
          <button class="minus" aria-label="-1 A">−</button>
          <div class="value target"></div>
          <button class="plus" aria-label="+1 A">+</button>
        </div>
      </div>
    </div>
  </ha-card>`;

class DepowCard extends HTMLElement {
  /** HA builds the visual editor from this description. */
  static getConfigForm() {
    return { schema: [{ name: "device", selector: { device: { integration: "depow" } } }] };
  }

  static getStubConfig() {
    return {}; // no device: the card takes the first charger
  }

  setConfig(config) {
    this._config = config;
    if (!this.shadowRoot) {
      // Shadow DOM: our styles do not leak out, HA's do not leak in
      this.attachShadow({ mode: "open" }).innerHTML = TEMPLATE;
      this._find(".minus").addEventListener("click", () => this._changeCurrent(-1));
      this._find(".plus").addEventListener("click", () => this._changeCurrent(1));
      this._find(".scene").addEventListener("click", () => this._showStatus());
    }
    if (this._hass) this._update();
  }

  set hass(hass) {
    this._hass = hass;
    this._update();
  }

  getCardSize() {
    return 3;
  }

  _find(selector) {
    return this.shadowRoot.querySelector(selector);
  }

  /** State of one of our entities. Found by translation key: the user may rename entity IDs. */
  _state(domain, matches) {
    const entities = Object.values(this._hass.entities).filter((entity) => entity.platform === "depow");
    const device = this._config.device || entities[0]?.device_id;
    return entities
      .filter((entity) => entity.device_id === device && entity.entity_id.startsWith(`${domain}.`))
      .map((entity) => ({ entity, state: this._hass.states[entity.entity_id] }))
      .find(({ entity, state }) => state && matches(entity, state))?.state;
  }

  _update() {
    const labels = LABELS[this._hass.language] || LABELS.en;
    const status = this._state("sensor", (entity) => entity.translation_key === "status");
    const actual = this._state("sensor", (entity) => entity.translation_key === "current_l1");
    // The power sensor has no translation key: HA names it after its device class
    const power = this._state("sensor", (entity, state) => state.attributes.device_class === "power");
    const target = this._state("number", (entity) => entity.translation_key === "charge_current");
    this._status = status;
    this._target = target;

    this._find(".scene").className = `scene ${DRAWINGS[status?.state] || ""}`;
    this._find(".status").textContent = status ? this._hass.formatEntityState(status) : labels.missing;
    this._find(".power").textContent = this._format(power);
    this._find(".actual").textContent = this._format(actual);
    this._find(".target").textContent = this._format(target);
    this._find(".actual-label").textContent = labels.actual;
    this._find(".setpoint-label").textContent = labels.setpoint;

    const value = Number(target?.state); // NaN when unavailable: both buttons are disabled
    this._find(".minus").disabled = !(value > target?.attributes.min);
    this._find(".plus").disabled = !(value < target?.attributes.max);
  }

  /** Text with the unit, in the user's language and number format. */
  _format(state) {
    const known = state && !["unavailable", "unknown"].includes(state.state);
    return known ? this._hass.formatEntityState(state) : "–";
  }

  _changeCurrent(step) {
    this._hass.callService("number", "set_value", {
      entity_id: this._target.entity_id,
      value: Number(this._target.state) + step,
    });
  }

  /** Open HA's own dialog (history, etc.) for the status. */
  _showStatus() {
    if (!this._status) return;
    this.dispatchEvent(
      new CustomEvent("hass-more-info", {
        detail: { entityId: this._status.entity_id },
        bubbles: true,
        composed: true, // lets the event leave the shadow DOM
      }),
    );
  }
}

customElements.define("depow-card", DepowCard);

// Adds the card to the "Add card" dialog
window.customCards = window.customCards || [];
window.customCards.push({
  type: "depow-card",
  name: "Depow",
  description: "State, power and current of a Depow charger",
  preview: true,
});
