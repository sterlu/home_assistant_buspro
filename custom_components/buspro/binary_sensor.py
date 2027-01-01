"""
This component provides binary sensor support for Buspro.

For more details about this platform, please refer to the documentation at
https://home-assistant.io/components/...
"""

import logging

import homeassistant.helpers.config_validation as cv
import voluptuous as vol
from homeassistant.components.binary_sensor import (
    PLATFORM_SCHEMA, 
    BinarySensorDeviceClass,
    BinarySensorEntity,
)
from homeassistant.const import (
    CONF_NAME, 
    CONF_DEVICES, 
    CONF_ADDRESS, 
    CONF_TYPE, 
    CONF_DEVICE_CLASS, 
    CONF_SCAN_INTERVAL,
)
from homeassistant.core import callback
from homeassistant.helpers.event import async_track_time_interval

from datetime import timedelta
from ..buspro import DATA_BUSPRO

_LOGGER = logging.getLogger(__name__)

DEFAULT_CONF_DEVICE_CLASS = "None"
DEFAULT_CONF_SCAN_INTERVAL = 0
DEFAULT_CONF_DEVICE= "None"
CONF_DEVICE = "device"
CONF_MOTION = 'motion'
CONF_DRY_CONTACT_1 = 'dry_contact_1'
CONF_DRY_CONTACT_2 = 'dry_contact_2'
CONF_UNIVERSAL_SWITCH = 'universal_switch'
CONF_SINGLE_CHANNEL = 'single_channel'
CONF_DRY_CONTACT = 'dry_contact'

SENSOR_TYPES = {
    CONF_MOTION,
    CONF_DRY_CONTACT_1,
    CONF_DRY_CONTACT_2,
    CONF_UNIVERSAL_SWITCH,
    CONF_SINGLE_CHANNEL,
    CONF_DRY_CONTACT,
}

PLATFORM_SCHEMA = PLATFORM_SCHEMA.extend({
    vol.Required(CONF_DEVICES):
        vol.All(cv.ensure_list, [
            vol.All({
                vol.Required(CONF_ADDRESS): cv.string,
                vol.Required(CONF_NAME): cv.string,
                vol.Required(CONF_TYPE): vol.In(SENSOR_TYPES),
                vol.Optional(CONF_DEVICE_CLASS, default=DEFAULT_CONF_DEVICE_CLASS): cv.string,
                vol.Optional(CONF_DEVICE, default=DEFAULT_CONF_DEVICE): cv.string,
                vol.Optional(CONF_SCAN_INTERVAL, default=DEFAULT_CONF_SCAN_INTERVAL): cv.string,
            })
        ])
})


def _parse_device_class(value, name):
    """Return a valid device class or None. The default "None" means it was not set."""
    if value.lower() == "none":
        return None
    try:
        return BinarySensorDeviceClass(value)
    except ValueError:
        _LOGGER.warning("Ignoring unknown device class '%s' for binary sensor '%s'", value, name)
        return None


# noinspection PyUnusedLocal
async def async_setup_platform(hass, config, async_add_entites, discovery_info=None):
    """Set up Buspro switch devices."""
    # noinspection PyUnresolvedReferences
    from .pybuspro.devices import Sensor

    hdl = hass.data[DATA_BUSPRO].hdl
    devices = []
    used_identifiers = set()

    for device_config in config[CONF_DEVICES]:
        address = device_config[CONF_ADDRESS]
        name = device_config[CONF_NAME]
        sensor_type = device_config[CONF_TYPE]
        device_class = _parse_device_class(device_config[CONF_DEVICE_CLASS], name)
        device = device_config[CONF_DEVICE]
        if sensor_type == CONF_DRY_CONTACT and (device is None or device == "None"):
            device = "dry_contact"

        universal_switch_number = None
        channel_number = None
        switch_number = None

        scan_interval = device_config[CONF_SCAN_INTERVAL]
        interval = 0
        if scan_interval is not None:
            interval = int(scan_interval)
            
        address2 = address.split('.')
        device_address = (int(address2[0]), int(address2[1]))

        if sensor_type == CONF_UNIVERSAL_SWITCH:
            universal_switch_number = int(address2[2])
            _LOGGER.debug("Adding binary sensor '{}' with address {}, universal_switch_number {}, sensor type '{}' "
                            "and device class '{}'".format(name, device_address, universal_switch_number, sensor_type,
                            device_class))
        elif sensor_type == CONF_SINGLE_CHANNEL:
            channel_number = int(address2[2])
            _LOGGER.debug("Adding binary sensor '{}' with address {}, channel_number {}, sensor type '{}' and "
                            "device class '{}'".format(name, device_address, channel_number, sensor_type, device_class))
        elif sensor_type == CONF_DRY_CONTACT:
            switch_number = int(address2[2])
            _LOGGER.debug("Adding binary sensor '{}' with address {}, switch_number '{}' and "
                            "device class '{}'".format(name, device_address, switch_number, device_class))
        else:
            _LOGGER.debug("Adding binary sensor '{}' with address {}, sensor type '{}' and device class '{}'".
                            format(name, device_address, sensor_type, device_class))

        sensor = Sensor(hdl, device_address, universal_switch_number=universal_switch_number,
                        channel_number=channel_number,device=device, switch_number=switch_number, name=name)

        # motion, dry_contact_1 and dry_contact_2 on one device share an identifier, and Home
        # Assistant only accepts the first. That one keeps its id, so existing entities are
        # unchanged, and the others get the sensor type appended.
        unique_id = sensor.device_identifier
        if unique_id in used_identifiers:
            unique_id = f"{unique_id}-{sensor_type}"
        used_identifiers.add(sensor.device_identifier)

        devices.append(BusproBinarySensor(hass, sensor, sensor_type, device_class, interval, unique_id))

    async_add_entites(devices)


# noinspection PyAbstractClass
class BusproBinarySensor(BinarySensorEntity):
    """Representation of a Buspro switch."""

    def __init__(self, hass, device, sensor_type, device_class, scan_interval, unique_id):
        self._hass = hass
        self._device = device
        self._device_class = device_class
        self._sensor_type = sensor_type
        self._scan_interval = scan_interval
        self._unique_id = unique_id

        self.async_register_callbacks()

    @callback
    def async_register_callbacks(self):
        """Register callbacks to update hass after device was changed."""

        # noinspection PyUnusedLocal
        async def after_update_callback(device):
            """Call after device was updated."""
            self.async_write_ha_state()

        self._device.register_device_updated_cb(after_update_callback)

    async def async_added_to_hass(self):
        """Poll at the configured interval. Zero means relying on what the device sends by itself."""
        if self._scan_interval > 0:
            self.async_on_remove(async_track_time_interval(
                self.hass, self.async_update, timedelta(seconds=self._scan_interval)))

    @property
    def should_poll(self):
        """Home Assistant polls a whole platform at one interval, so polling is handled above."""
        return False

    async def async_update(self, *args):
        await self._device.read_sensor_status()

    @property
    def name(self):
        """Return the display name of this light."""
        return self._device.name

    @property
    def available(self):
        """Return True if entity is available."""
        return self._hass.data[DATA_BUSPRO].connected

    @property
    def device_class(self):
        """Return the class of this sensor."""
        return self._device_class

    @property
    def unique_id(self):
        """Return the unique id."""
        return self._unique_id

    @property
    def is_on(self):
        """Return true if the binary sensor is on."""
        if self._sensor_type == CONF_MOTION:
            # _LOGGER.info("----> {}".format(self._device.movement))
            return self._device.movement
        if self._sensor_type == CONF_DRY_CONTACT_1:
            # _LOGGER.info("----> {}".format(self._device.dry_contact_1_is_on))
            return self._device.dry_contact_1_is_on
        if self._sensor_type == CONF_DRY_CONTACT_2:
            return self._device.dry_contact_2_is_on
        if self._sensor_type == CONF_UNIVERSAL_SWITCH:
            return self._device.universal_switch_is_on
        if self._sensor_type == CONF_SINGLE_CHANNEL:
            return self._device.single_channel_is_on
        if self._sensor_type == CONF_DRY_CONTACT:
            return self._device.switch_status
