"""
This component provides cover support for Buspro.

For more details about this platform, please refer to the documentation at
https://home-assistant.io/components/...
"""

import logging

import homeassistant.helpers.config_validation as cv
import voluptuous as vol
from homeassistant.components.cover import (
    ATTR_POSITION,
    PLATFORM_SCHEMA,
    CoverDeviceClass,
    CoverEntity,
    CoverEntityFeature,
)
from homeassistant.const import CONF_DEVICES, CONF_NAME

from ..buspro import DATA_BUSPRO

_LOGGER = logging.getLogger(__name__)

CONF_ADJUSTABLE = "adjustable"
CONF_OPENING_TIME = "opening_time"

DEFAULT_ADJUSTABLE = True
DEFAULT_OPENING_TIME = 20

DEVICE_SCHEMA = vol.Schema({
    vol.Required(CONF_NAME): cv.string,
    vol.Optional(CONF_OPENING_TIME, default=DEFAULT_OPENING_TIME): cv.positive_int,
    vol.Optional(CONF_ADJUSTABLE, default=DEFAULT_ADJUSTABLE): cv.boolean,
})

PLATFORM_SCHEMA = PLATFORM_SCHEMA.extend({
    vol.Required(CONF_DEVICES): {cv.string: DEVICE_SCHEMA},
})


# noinspection PyUnusedLocal
async def async_setup_platform(hass, config, async_add_entites, discovery_info=None):
    """Set up Buspro cover devices."""
    # noinspection PyUnresolvedReferences
    from .pybuspro.devices import AdjustableCover, Cover

    hdl = hass.data[DATA_BUSPRO].hdl
    entities = []

    for address, device_config in config[CONF_DEVICES].items():
        name = device_config[CONF_NAME]
        adjustable = device_config[CONF_ADJUSTABLE]
        subnet_id, device_id, channel_number = (int(part) for part in address.split('.'))
        device_address = (subnet_id, device_id)
        _LOGGER.debug("Adding cover '%s' with address %s, channel number %s, adjustable %s",
                      name, device_address, channel_number, adjustable)

        if adjustable:
            device = AdjustableCover(hdl, device_address, channel_number, name,
                                     device_config[CONF_OPENING_TIME])
        else:
            device = Cover(hdl, device_address, channel_number, name)
        entities.append(BusproCover(hass, device))

    async_add_entites(entities)


# noinspection PyAbstractClass
class BusproCover(CoverEntity):
    """Representation of a Buspro cover."""

    _attr_device_class = CoverDeviceClass.SHUTTER
    _attr_should_poll = False

    def __init__(self, hass, device):
        self._hass = hass
        self._device = device
        self._attr_name = device.name
        self._attr_unique_id = device.device_identifier
        self._attr_supported_features = (
            CoverEntityFeature.OPEN | CoverEntityFeature.CLOSE | CoverEntityFeature.STOP
        )
        if device.adjustable:
            self._attr_supported_features |= CoverEntityFeature.SET_POSITION

    async def async_added_to_hass(self):
        """Update the state in hass whenever the device changes."""

        # noinspection PyUnusedLocal
        async def after_update_callback(device):
            self.async_write_ha_state()

        self._device.register_device_updated_cb(after_update_callback)
        self.async_on_remove(
            lambda: self._device.unregister_device_updated_cb(after_update_callback))

    @property
    def available(self):
        """Return True if entity is available."""
        return self._hass.data[DATA_BUSPRO].connected

    @property
    def is_closed(self):
        """Return whether the cover is closed, or None if that is unknown."""
        return self._device.is_closed

    @property
    def is_closing(self):
        """Return whether the cover is closing."""
        return self._device.is_closing

    @property
    def is_opening(self):
        """Return whether the cover is opening."""
        return self._device.is_opening

    @property
    def current_cover_position(self):
        """Return the estimated position, or None if the cover is not adjustable."""
        return self._device.current_cover_position

    async def async_open_cover(self, **kwargs):
        """Instruct the cover to open."""
        await self._device.set_open()

    async def async_close_cover(self, **kwargs):
        """Instruct the cover to close."""
        await self._device.set_close()

    async def async_stop_cover(self, **kwargs):
        """Instruct the cover to stop."""
        await self._device.set_stop()

    async def async_set_cover_position(self, **kwargs):
        """Instruct the cover to move to a position."""
        await self._device.set_position(kwargs[ATTR_POSITION])
