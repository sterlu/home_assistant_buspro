"""
This component provides climate support for Buspro.

For more details about this platform, please refer to the documentation at
https://home-assistant.io/components/...
"""

import logging
from datetime import timedelta
from typing import Optional, List

import homeassistant.helpers.config_validation as cv
import homeassistant.helpers.event as event
import voluptuous as vol
from homeassistant.components.climate import (
    ATTR_HVAC_MODE,
    PLATFORM_SCHEMA,
    ClimateEntity,
    ClimateEntityFeature,
    HVACMode,
    HVACAction,
)
from homeassistant.const import (
    CONF_NAME,
    CONF_DEVICES,
    CONF_ADDRESS,
    ATTR_TEMPERATURE,
    UnitOfTemperature,
)
from homeassistant.core import callback

from ..buspro import DATA_BUSPRO
# noinspection PyUnresolvedReferences
from .pybuspro.devices.climate import ControlPanelAC
# noinspection PyUnresolvedReferences
from .pybuspro.helpers.enums import OnOffStatus, PanelHeatingMode

_LOGGER = logging.getLogger(__name__)

# How often Home Assistant polls the entities that ask for it (panel_heating and
# dlp_heating). The platform option scan_interval overrides it.
SCAN_INTERVAL = timedelta(minutes=2)

PRESET_NONE = "none"
PRESET_AWAY = "away"
PRESET_HOME = "home"
PRESET_SLEEP = "sleep"

HA_PRESET_TO_HDL = {
    PRESET_NONE: 1,     # Normal
    PRESET_HOME: 2,     # Day
    PRESET_SLEEP: 3,    # Night
    PRESET_AWAY: 4,     # Away
}
HDL_TO_HA_PRESET = {
    1: PRESET_NONE,     # Normal
    2: PRESET_HOME,     # Day
    3: PRESET_SLEEP,    # Night
    4: PRESET_AWAY,     # Away
}

CONF_PRESET_MODES = "preset_modes"
CONF_RELAY_ADDRESS = "relay_address"
CONF_SENSOR_ADDRESS = "sensor_address"
CONF_CHANNEL = "channel"
CONF_MIN_TEMP = "min_temp"
CONF_MAX_TEMP = "max_temp"
CONF_CLIMATE_TYPE = "type"

# Each type is a different HDL protocol, see pybuspro/devices/climate.py.
CONF_CLIMATE_TYPE_AC = "ac"                         # AC on a control panel
CONF_CLIMATE_TYPE_PANEL_HEATING = "panel_heating"   # heating zone on a control panel
CONF_CLIMATE_TYPE_FLOOR_HEATING = "floor_heating"   # channel of a floor heating module
CONF_CLIMATE_TYPE_DLP_HEATING = "dlp_heating"       # thermostat of a DLP panel
CLIMATE_TYPES = {
    CONF_CLIMATE_TYPE_AC,
    CONF_CLIMATE_TYPE_PANEL_HEATING,
    CONF_CLIMATE_TYPE_FLOOR_HEATING,
    CONF_CLIMATE_TYPE_DLP_HEATING,
}


def _parse_address(address):
    """Split "subnet.device" or "subnet.device.channel". The channel is None if left out."""
    parts = [int(part) for part in address.split('.')]
    return (parts[0], parts[1]), parts[2] if len(parts) > 2 else None


def _get_channel(device_config):
    """Return the channel from its own option or else from the address, or None."""
    _, channel = _parse_address(device_config[CONF_ADDRESS])
    return device_config.get(CONF_CHANNEL, channel)


def _validate_device(device_config):
    """Reject combinations that would otherwise do something else than intended."""
    relay_address = device_config[CONF_RELAY_ADDRESS]
    if relay_address and not _parse_address(relay_address)[1]:
        raise vol.Invalid("relay_address needs a channel, for example 1.0.10")

    if device_config[CONF_CLIMATE_TYPE] == CONF_CLIMATE_TYPE_PANEL_HEATING:
        # Don't guess the zone: a wrong one would heat another room.
        _, address_channel = _parse_address(device_config[CONF_ADDRESS])
        channel = _get_channel(device_config)
        if not channel:
            raise vol.Invalid("panel_heating needs a zone, for example address 1.3.2")
        if address_channel not in (None, channel):
            raise vol.Invalid("channel differs from the zone in address")
        if device_config[CONF_PRESET_MODES]:
            raise vol.Invalid("panel_heating does not support preset_modes")
    elif CONF_SENSOR_ADDRESS in device_config:
        raise vol.Invalid("sensor_address is only supported by panel_heating")
    return device_config


PLATFORM_SCHEMA = PLATFORM_SCHEMA.extend({
    vol.Required(CONF_DEVICES):
        vol.All(cv.ensure_list, [
            vol.All({
                vol.Required(CONF_ADDRESS): cv.string,
                vol.Required(CONF_NAME): cv.string,
                vol.Optional(CONF_PRESET_MODES, default=[]): vol.All(
                    cv.ensure_list, [vol.In(HA_PRESET_TO_HDL)]
                ),
                vol.Optional(CONF_RELAY_ADDRESS, default=''): cv.string,
                vol.Optional(CONF_SENSOR_ADDRESS): cv.string,
                vol.Optional(CONF_CLIMATE_TYPE, default=CONF_CLIMATE_TYPE_AC): vol.In(CLIMATE_TYPES),
                vol.Optional(CONF_CHANNEL): cv.positive_int,
                vol.Optional(CONF_MIN_TEMP): vol.Coerce(float),
                vol.Optional(CONF_MAX_TEMP): vol.Coerce(float),
            }, _validate_device)
        ])
})


# noinspection PyUnusedLocal
async def async_setup_platform(hass, config, async_add_entites, discovery_info=None):
    """Set up Buspro climate devices."""
    hdl = hass.data[DATA_BUSPRO].hdl
    entities = []

    for device_config in config[CONF_DEVICES]:
        entity = _create_entity(hass, hdl, device_config)
        if CONF_MIN_TEMP in device_config:
            entity._attr_min_temp = device_config[CONF_MIN_TEMP]
        if CONF_MAX_TEMP in device_config:
            entity._attr_max_temp = device_config[CONF_MAX_TEMP]
        entities.append(entity)

    async_add_entites(entities)
    for entity in entities:
        await entity.async_read_status()


def _create_entity(hass, hdl, device_config):
    """Create the device and entity for one configured climate device."""
    # noinspection PyUnresolvedReferences
    from .pybuspro.devices import Climate, DlpHeating, FloorHeating, PanelHeating, Sensor

    climate_type = device_config[CONF_CLIMATE_TYPE]
    name = device_config[CONF_NAME]
    preset_modes = device_config[CONF_PRESET_MODES]
    device_address, _ = _parse_address(device_config[CONF_ADDRESS])
    channel = _get_channel(device_config)
    _LOGGER.debug("Adding climate '%s' of type %s with address %s and channel %s",
                  name, climate_type, device_address, channel)

    relay = None
    if device_config[CONF_RELAY_ADDRESS]:
        relay_address, relay_channel = _parse_address(device_config[CONF_RELAY_ADDRESS])
        relay = Sensor(hdl, relay_address, channel_number=relay_channel)

    if climate_type == CONF_CLIMATE_TYPE_PANEL_HEATING:
        sensor_address = None
        if CONF_SENSOR_ADDRESS in device_config:
            address, sensor_channel = _parse_address(device_config[CONF_SENSOR_ADDRESS])
            sensor_address = (address, sensor_channel or 1)
        device = PanelHeating(hdl, device_address, channel, name, sensor_address)
        return BusproPanelHeating(hass, device, preset_modes, relay)

    if climate_type == CONF_CLIMATE_TYPE_FLOOR_HEATING:
        device = FloorHeating(hdl, device_address, channel or 1, name)
        return BusproFloorHeating(hass, device, preset_modes, relay)

    if climate_type == CONF_CLIMATE_TYPE_DLP_HEATING:
        return BusproDlpHeating(hass, DlpHeating(hdl, device_address, name), preset_modes, relay)

    return BusproClimate(hass, Climate(hdl, device_address, name), preset_modes, relay)


# noinspection PyAbstractClass
class BusproClimateBase(ClimateEntity):
    """What all Buspro climate entities have in common."""

    _attr_should_poll = False
    _attr_target_temperature_step = 1
    _attr_supported_features = (
        ClimateEntityFeature.TARGET_TEMPERATURE |
        ClimateEntityFeature.PRESET_MODE |
        ClimateEntityFeature.TURN_OFF |
        ClimateEntityFeature.TURN_ON
    )
    _enable_turn_on_off_backwards_compatibility = False

    def __init__(self, hass, device, preset_modes, relay):
        self._hass = hass
        self._device = device
        self._relay = relay
        self._attr_name = device.name
        self._attr_unique_id = device.device_identifier
        self._attr_preset_modes = [
            preset for preset in HA_PRESET_TO_HDL if preset in preset_modes] or None

    async def async_added_to_hass(self):
        """Update the state in hass whenever the device or its relay changes."""
        for device in (self._device, self._relay):
            if device is not None:
                device.register_device_updated_cb(self._async_device_updated)
                self.async_on_remove(
                    lambda device=device: device.unregister_device_updated_cb(self._async_device_updated))

    async def _async_device_updated(self, device):
        self.async_write_ha_state()

    @property
    def available(self):
        """Return True if entity is available."""
        return self._hass.data[DATA_BUSPRO].connected

    @property
    def native_temperature_unit(self):
        """Return the unit of measurement."""
        return UnitOfTemperature.CELSIUS

    @property
    def native_current_temperature(self):
        """Return the current temperature."""
        return self._device.temperature

    @property
    def native_target_temperature(self):
        """Return the temperature we try to reach."""
        return self._device.target_temperature

    # Home Assistant 2026.11 added the "native_" prefix. Older versions only know these names.
    temperature_unit = native_temperature_unit
    current_temperature = native_current_temperature
    target_temperature = native_target_temperature

    @property
    def preset_mode(self) -> Optional[str]:
        """Return the current preset mode, e.g., home, away, temp."""
        return HDL_TO_HA_PRESET.get(self._device.mode, PRESET_NONE)

    async def async_read_status(self):
        """Read the status of the device."""
        await self._device.read_status()
        self.async_write_ha_state()


# noinspection PyAbstractClass
class BusproClimate(BusproClimateBase):
    """An AC that is controlled by a panel."""

    _attr_hvac_modes = [HVACMode.COOL, HVACMode.OFF]

    def __init__(self, hass, device, preset_modes, relay):
        super().__init__(hass, device, preset_modes, relay)
        self._is_on = device.is_on
        self._mode = device.mode  # 1/3/4

    async def async_added_to_hass(self):
        """Also poll every hour."""
        await super().async_added_to_hass()
        # Stagger per HDL device so hourly polls don't all fire at once; same
        # device's channels share the offset so the dedup still collapses them.
        stagger = hash(str(self._device._device_address)) % 300

        @callback
        def _start_polling(_now):
            self.async_on_remove(event.async_track_time_interval(
                self.hass, self.async_update, timedelta(minutes=60)))

        self.async_on_remove(event.async_call_later(self.hass, stagger, _start_polling))

    async def _async_device_updated(self, device):
        if device is self._device:
            self._is_on = device.is_on
            self._mode = device.mode
        await super()._async_device_updated(device)

    async def async_update(self, *args):
        """Fetch new state data for this AC."""
        await self.async_read_status()
        await self._device.read_temperature()
        self.async_write_ha_state()

    @property
    def preset_mode(self) -> Optional[str]:
        """Return the current preset mode, e.g., home, away, temp."""
        return HDL_TO_HA_PRESET.get(self._mode, PRESET_NONE)

    async def async_set_preset_mode(self, preset_mode: str) -> None:
        """Set new preset mode."""
        if preset_mode not in list(HA_PRESET_TO_HDL):
            preset_mode = PRESET_NONE
        mode = HA_PRESET_TO_HDL[preset_mode]

        _LOGGER.debug(f"Setting preset mode to '{preset_mode}' ({mode}) for device '{self._device.name}'")

        climate_control = ControlPanelAC()
        climate_control.status = mode

        await self._device.control_ac_status(climate_control)
        # Optimistic: preset_mode derives from _mode; update it before writing
        # state so Google/UI reflect the change without waiting for the bus.
        self._mode = mode
        self._is_on = mode != OnOffStatus.OFF.value
        self.async_write_ha_state()

    @property
    def hvac_action(self) -> Optional[str]:
        """Return current action ie. heating, idle, off."""
        if self._is_on:
            if self._relay is None or self._relay.single_channel_is_on:
                return HVACAction.COOLING
            return HVACAction.IDLE
        else:
            return HVACAction.OFF

    @property
    def hvac_mode(self) -> Optional[str]:
        """Return current operation ie. heat, cool, idle."""
        if self._is_on:
            return HVACMode.COOL
        else:
            return HVACMode.OFF

    async def async_set_hvac_mode(self, hvac_mode: str) -> None:
        """Set operation mode."""
        if hvac_mode == HVACMode.OFF:
            climate_control = ControlPanelAC()
            climate_control.status = OnOffStatus.OFF.value
            await self._device.control_ac_status(climate_control)
            # Optimistic: hvac_mode derives from _is_on, which otherwise only
            # updates when the panel's response telegram arrives. Set it now so
            # the state written below (and returned to Google) is the new mode.
            self._is_on = False
            self.async_write_ha_state()
        elif hvac_mode == HVACMode.COOL:
            climate_control = ControlPanelAC()
            climate_control.status = OnOffStatus.ON.value
            await self._device.control_ac_status(climate_control)
            self._is_on = True
            self.async_write_ha_state()
        else:
            _LOGGER.error("Unrecognized hvac mode: %s", hvac_mode)
            return

    async def async_set_temperature(self, **kwargs):
        """Set new target temperature."""
        temperature = kwargs.get(ATTR_TEMPERATURE)
        if temperature is None:
            return

        climate_control = ControlPanelAC()
        target_temperature = int(temperature)

        _LOGGER.debug(f"Setting temperature to {target_temperature}")

        climate_control.normal_temperature = target_temperature
     
        await self._device.control_ac_temperature(climate_control)
        self.async_write_ha_state()

    async def async_turn_off(self) -> None:
        await self.async_set_hvac_mode(HVACMode.OFF)

    async def async_turn_on(self) -> None:
        await self.async_set_hvac_mode(HVACMode.COOL)


# noinspection PyAbstractClass
class BusproFloorHeating(BusproClimateBase):
    """A channel of a floor heating module, and the base of the other heating types."""

    # Shown while the heating is on
    _on_mode = HVACMode.HEAT
    _on_action = HVACAction.HEATING

    @property
    def _is_active(self):
        """Return whether heat is flowing right now, or None if that is unknown."""
        if self._relay is not None and self._relay.single_channel_is_known:
            return self._relay.single_channel_is_on
        return self._device.valve_status

    @property
    def hvac_action(self) -> Optional[str]:
        """Return current action ie. heating, idle, off, or None if that is unknown."""
        if self._device.is_on is None:
            return None
        if not self._device.is_on:
            return HVACAction.OFF
        return HVACAction.IDLE if self._is_active is False else self._on_action

    @property
    def hvac_mode(self) -> Optional[str]:
        """Return current operation, or None if the device hasn't reported it yet."""
        if self._device.is_on is None:
            return None
        return self._on_mode if self._device.is_on else HVACMode.OFF

    @property
    def hvac_modes(self) -> List[str]:
        """Return the list of available operation modes."""
        return [self._on_mode, HVACMode.OFF]

    async def async_set_hvac_mode(self, hvac_mode: str) -> None:
        """Turn the heating on or off."""
        await self._device.control_status(status=hvac_mode != HVACMode.OFF)
        self.async_write_ha_state()

    async def async_turn_off(self) -> None:
        await self.async_set_hvac_mode(HVACMode.OFF)

    async def async_turn_on(self) -> None:
        await self.async_set_hvac_mode(self._on_mode)

    async def async_set_preset_mode(self, preset_mode: str) -> None:
        """Set new preset mode."""
        await self._device.control_status(mode=HA_PRESET_TO_HDL[preset_mode])
        self.async_write_ha_state()

    async def async_set_temperature(self, **kwargs):
        """Set new target temperature."""
        temperature = kwargs.get(ATTR_TEMPERATURE)
        if temperature is None:
            return
        await self._device.control_status(target_temperature=temperature)
        self.async_write_ha_state()


# noinspection PyAbstractClass
class BusproDlpHeating(BusproFloorHeating):
    """The floor heating thermostat of a DLP panel."""

    _attr_should_poll = True

    async def async_update(self):
        """Ask for the current status. The answer arrives through the callbacks."""
        await self._device.read_status()


# noinspection PyAbstractClass
class BusproPanelHeating(BusproFloorHeating):
    """A heating zone of a control panel."""

    _attr_should_poll = True
    _attr_min_temp = 18
    _attr_max_temp = 30
    _attr_supported_features = (
        ClimateEntityFeature.TARGET_TEMPERATURE |
        ClimateEntityFeature.TURN_OFF |
        ClimateEntityFeature.TURN_ON
    )

    async def async_update(self):
        """Ask for the current status. The answer arrives through the callbacks."""
        await self._device.read_status()

    @property
    def _on_mode(self):
        # The panel decides this for the whole season, so it is only shown.
        return {
            PanelHeatingMode.Cool.value: HVACMode.COOL,
            PanelHeatingMode.Auto.value: HVACMode.HEAT_COOL,
        }.get(self._device.heating_mode, HVACMode.HEAT)

    @property
    def _on_action(self):
        # Without a relay it is unknown whether the zone is calling for heat.
        if not self._is_active:
            return None
        return {
            HVACMode.HEAT: HVACAction.HEATING,
            HVACMode.COOL: HVACAction.COOLING,
        }.get(self._on_mode)

    async def async_set_temperature(self, **kwargs):
        """Set new target temperature, and turn on or off if that is asked too."""
        if kwargs.get(ATTR_HVAC_MODE) is not None:
            await self.async_set_hvac_mode(kwargs[ATTR_HVAC_MODE])
        await super().async_set_temperature(**kwargs)
