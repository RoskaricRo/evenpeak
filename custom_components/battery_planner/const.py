"""Names used by the integration."""
DOMAIN = "battery_planner"
PLATFORMS = ["sensor", "switch", "button"]

# Required measurements
CONF_SOC = "soc"
CONF_BATTERY = "battery_power"
CONF_GRID = "grid_power"
CONF_LOAD = "load_power"
CONF_PV = "pv_power"
MEASUREMENTS = (CONF_SOC, CONF_BATTERY, CONF_GRID, CONF_LOAD, CONF_PV)

# Optional: what Copilot has set, only read and shown beside our plan
CONF_COPILOT_LIMIT = "copilot_limit"
CONF_COPILOT_SOC = "copilot_soc"
CONF_COPILOT_CHARGE = "copilot_charge"
CONF_COPILOT_CURRENT = "copilot_current"
COPILOT = (CONF_COPILOT_LIMIT, CONF_COPILOT_SOC, CONF_COPILOT_CHARGE, CONF_COPILOT_CURRENT)

# Optional: power sensors of the plugs of the two machines, only read
MACHINES = {"washer": "washer_power", "dryer": "dryer_power"}
MACHINE_WORDS = {"washer": ("pralni", "washing", "washer"), "dryer": ("sušil", "susil", "dryer")}

CONF_PANELS = "panels"
CONF_AREA = "alert_area"
CONF_ALERTS = "use_alerts"
CONF_EVENTS = "alert_events"
CONF_WEATHER = "weather_entity"  # only for the 3D picture
CONDITIONS = (
    "sunny", "clear-night", "partlycloudy", "cloudy", "fog", "rainy", "pouring", "snowy", "snowy-rainy", "hail",
    "lightning", "lightning-rainy", "windy", "windy-variant", "exceptional",
)


def find_weather(hass) -> str | None:
    """The weather entity to use when none was chosen: one that works now. ARSO first, then Home Assistant's own."""
    states = [s for s in hass.states.async_all("weather") if s.state not in ("unavailable", "unknown")]
    
    def rank(state) -> tuple:
        arso = "arso" in state.entity_id or "Agencija RS za okolje" in str(state.attributes.get("attribution"))
        return not arso, state.entity_id not in ("weather.forecast_home", "weather.home"), state.entity_id

    return min(states, key=rank).entity_id if states else None

# The names Solarman (davidrapan/ha-solarman) gives to the entities of a Deye hybrid inverter
SOLARMAN_NAMES = {
    CONF_SOC: ("sensor", "Battery"),
    CONF_BATTERY: ("sensor", "Battery Power"),
    CONF_GRID: ("sensor", "Grid Power"),
    CONF_LOAD: ("sensor", "Load Power"),
    CONF_PV: ("sensor", "PV Power"),
    CONF_COPILOT_LIMIT: ("number", "Grid Peak shaving"),
    CONF_COPILOT_SOC: ("number", "Program 1 SOC"),
    CONF_COPILOT_CHARGE: ("select", "Program 1 Charging"),
    CONF_COPILOT_CURRENT: ("number", "Battery Grid Charging Current"),
    "peak_switch": ("switch", "Grid Peak shaving"),
    "time_of_use": ("select", "Time of Use"),
    "grid_switch": ("switch", "Battery Grid Charging"),
    "max_charge": ("number", "Battery Max Charging Current"),
}

# Solarman names the ids after the device and the entity. Only used to pre-fill the form when the names above are not found.
GUESSES = {
    CONF_SOC: "sensor.deye_solar_inverter_battery",
    CONF_BATTERY: "sensor.deye_solar_inverter_battery_power",
    CONF_GRID: "sensor.deye_solar_inverter_grid_power",
    CONF_LOAD: "sensor.deye_solar_inverter_load_power",
    CONF_PV: "sensor.deye_solar_inverter_pv_power",
    CONF_COPILOT_LIMIT: "number.deye_solar_inverter_grid_peak_shaving",
    CONF_COPILOT_SOC: "number.deye_solar_inverter_program_1_soc",
    CONF_COPILOT_CHARGE: "select.deye_solar_inverter_program_1_charging",
    CONF_COPILOT_CURRENT: "number.deye_solar_inverter_battery_grid_charging_current",
}
