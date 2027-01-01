import asyncio
import struct

# from ..helpers.generics import Generics
from .control import _ReadSensorStatus, _ReadStatusOfUniversalSwitch, _ReadStatusOfChannels, _ReadFloorHeatingStatus, \
    _ReadDryContactStatus, _ReadSensorsInOneStatus, _ReadMotionSensorStatus, _ReadFloorHeatingTemperatureLegacy
from .device import Device
from ..helpers.enums import *


class Sensor(Device):
    # What a BroadcastSensorValue telegram contains, given by its second byte
    VALUE_HUMIDITY = 3  # in tenths of a percent
    VALUE_BRIGHTNESS = 4  # in lux

    def __init__(self, buspro, device_address, universal_switch_number=None, channel_number=None, device=None,
                 switch_number=None, name="", delay_read_current_state_seconds=0, listen_only=False):
        super().__init__(buspro, device_address, name)

        self._buspro = buspro
        self._device_address = device_address
        self._universal_switch_number = universal_switch_number
        self._channel_number = channel_number
        self._name = name
        self._device = device
        self._switch_number = switch_number
        # For values that the device broadcasts by itself and that can't be requested
        self._listen_only = listen_only
        
        self._current_temperature = None
        self._brightness = None
        self._humidity = None
        self._motion_sensor = None
        self._sonic = None
        self._dry_contact_1_status = None
        self._dry_contact_2_status = None
        self._universal_switch_status = OnOffStatus.OFF
        self._channel_status = None
        self._switch_status = 0

        self.register_telegram_received_cb(self._telegram_received_cb)
        self._call_read_current_status_of_sensor(run_from_init=True)

    def _telegram_received_cb(self, telegram):
        if self._device == "panel":
            self._handle_panel_telegram(telegram)
            return

        if telegram.operate_code == OperateCode.ReadSensorStatusResponse:
            success_or_fail = telegram.payload[0]
            self._current_temperature = telegram.payload[1]
            brightness_high = telegram.payload[2]
            brightness_low = telegram.payload[3]
            self._motion_sensor = telegram.payload[4]
            self._sonic = telegram.payload[5]
            self._dry_contact_1_status = telegram.payload[6]
            self._dry_contact_2_status = telegram.payload[7]
            # payload[0] is the raw status byte (0xF8), so compare with the enum's byte value.
            if success_or_fail == SuccessOrFailure.Success.value[0]:
                self._brightness = (brightness_high << 8) | brightness_low
            self._call_device_updated()

        elif telegram.operate_code == OperateCode.ReadMotionSensorStatusResponse:
            self._motion_sensor = telegram.payload[3]
            self._call_device_updated()

        elif telegram.operate_code == OperateCode.ReadSensorsInOneStatusResponse:
            self._current_temperature = telegram.payload[1]
            self._motion_sensor = telegram.payload[7]
            self._dry_contact_1_status = telegram.payload[8]
            self._dry_contact_2_status = telegram.payload[9]
            self._call_device_updated()

        elif telegram.operate_code == OperateCode.BroadcastSensorStatusResponse:
            if len(telegram.payload) > 0:
                self._current_temperature = telegram.payload[0]
                brightness_high = telegram.payload[1]
                brightness_low = telegram.payload[2]
                self._motion_sensor = telegram.payload[3]
                self._sonic = telegram.payload[4]
                self._dry_contact_1_status = telegram.payload[5]
                self._dry_contact_2_status = telegram.payload[6]
                self._brightness = (brightness_high << 8) | brightness_low
                self._call_device_updated()

        elif telegram.operate_code == OperateCode.BroadcastSensorStatusAutoResponse:
            self._current_temperature = telegram.payload[0]
            #if self._device == "12in1":
             #   self._current_temperature = self._current_temperature - 20
            
            brightness_high = telegram.payload[1]
            brightness_low = telegram.payload[2]
            self._motion_sensor = telegram.payload[3]
            self._sonic = telegram.payload[4]
            self._dry_contact_1_status = telegram.payload[5]
            self._dry_contact_2_status = telegram.payload[6]
            self._brightness = (brightness_high << 8) | brightness_low
            self._call_device_updated()

        elif telegram.operate_code == OperateCode.ReadFloorHeatingStatusResponse:
            self._current_temperature = telegram.payload[1]
            self._call_device_updated()

        elif telegram.operate_code == OperateCode.BroadcastTemperatureResponse:
            self._current_temperature = telegram.payload[1]
            self._call_device_updated()

        elif telegram.operate_code == OperateCode.BroadcastSensorValue:
            self._handle_sensor_value(telegram)

        elif telegram.operate_code == OperateCode.ReadStatusOfUniversalSwitchResponse:
            switch_number = telegram.payload[0]
            universal_switch_status = telegram.payload[1]

            if switch_number == self._universal_switch_number:
                self._universal_switch_status = universal_switch_status
                self._call_device_updated()

        elif telegram.operate_code == OperateCode.BroadcastStatusOfUniversalSwitch:
            if self._universal_switch_number is not None and self._universal_switch_number <= telegram.payload[0]:
                self._universal_switch_status = telegram.payload[self._universal_switch_number]
                self._call_device_updated()

        elif telegram.operate_code == OperateCode.UniversalSwitchControlResponse:
            switch_number = telegram.payload[0]
            universal_switch_status = telegram.payload[1]

            if switch_number == self._universal_switch_number:
                self._universal_switch_status = universal_switch_status
                self._call_device_updated()

        elif telegram.operate_code == OperateCode.ReadStatusOfChannelsResponse:
            if self._channel_number:
                if self._channel_number <= telegram.payload[0]:
                    self._channel_status = telegram.payload[self._channel_number]
                    self._call_device_updated()

        elif telegram.operate_code == OperateCode.SingleChannelControlResponse:
            if self._channel_number == telegram.payload[0]:
                # if telegram.payload[1] == SuccessOrFailure.Success::
                self._channel_status = telegram.payload[2]
                self._call_device_updated()

        elif telegram.operate_code == OperateCode.ReadDryContactStatusResponse:
            if self._switch_number == telegram.payload[1]:
                self._switch_status = telegram.payload[2]
                self._call_device_updated()

    def _handle_sensor_value(self, telegram):
        """Handle a single value. The last two bytes contain it, high byte first."""
        payload = telegram.payload
        if telegram.source_address != self._device_address or len(payload) < 5:
            return
        value = (payload[-2] << 8) | payload[-1]
        if payload[1] == self.VALUE_HUMIDITY and value <= 1000:
            self._humidity = value / 10
        elif payload[1] == self.VALUE_BRIGHTNESS:
            self._brightness = value
        else:
            return
        self._call_device_updated()

    def _handle_panel_telegram(self, telegram):
        """Handle the readings of the sensors inside a control panel."""
        # Room sensors send their readings to the panel, so check who sent this.
        if telegram.source_address != self._device_address:
            return
        payload = telegram.payload
        if telegram.operate_code == OperateCode.ReadFloorHeatingTemperatureLegacyResponse and len(payload) >= 6:
            # The same for every zone
            temperature = struct.unpack('<f', bytes(payload[2:6]))[0]
            if not -50 < temperature < 100:  # also rejects NaN
                return
            self._current_temperature = round(temperature, 1)
        elif telegram.operate_code == OperateCode.ReadSensorsInOneStatusResponse and len(payload) >= 5:
            if payload[4] > 100:
                return
            self._humidity = payload[4]
        else:
            return
        self._call_device_updated()

    async def read_sensor_status(self):
        if self._listen_only:
            return
        if self._device == "panel":
            rt = _ReadFloorHeatingTemperatureLegacy(self._buspro)
            rt.subnet_id, rt.device_id = self._device_address
            rt.channel = 1
            await rt.send()
            return
        if self._universal_switch_number is not None:
            rsous = _ReadStatusOfUniversalSwitch(self._buspro)
            rsous.subnet_id, rsous.device_id = self._device_address
            rsous.switch_number = self._universal_switch_number
            await rsous.send()
        elif self._channel_number is not None:
            rsoc = _ReadStatusOfChannels(self._buspro)
            rsoc.subnet_id, rsoc.device_id = self._device_address
            await rsoc.send()
        elif self._device is not None and self._device == "dlp":
            rfhs = _ReadFloorHeatingStatus(self._buspro)
            rfhs.subnet_id, rfhs.device_id = self._device_address
            await rfhs.send()
        elif self._device is not None and self._device == "dry_contact":
            rdcs = _ReadDryContactStatus(self._buspro)
            rdcs.subnet_id, rdcs.device_id = self._device_address
            rdcs.switch_number = self._switch_number
            await rdcs.send()
        elif self._device is not None and self._device == "sensors_in_one":
            rsios = _ReadSensorsInOneStatus(self._buspro)
            rsios.subnet_id, rsios.device_id = self._device_address
            await rsios.send()
        elif self._device is not None and self._device == "pir":#CMS-PIR Motion Only Fetch
            rms = _ReadMotionSensorStatus(self._buspro)
            rms.subnet_id, rms.device_id = self._device_address
            await rms.send()
        else:#8 in 1
            rss = _ReadSensorStatus(self._buspro)
            rss.subnet_id, rss.device_id = self._device_address
            await rss.send()


    @property
    def temperature(self):
        """Return the temperature, or None if no reading has been received yet."""
        if self._current_temperature is None:
            return None
        if self._device is not None and self._device == "dlp":
            return self._current_temperature
        if self._device is not None and self._device == "12in1":
            return self._current_temperature - 20
        if self._device is not None and self._device == "8in1":
            return self._current_temperature - 20
        #return self._current_temperature - 20 #removed this offset of 20 degree
        return self._current_temperature
    @property
    def brightness(self):
        """Return the illuminance, or None if no reading has been received yet."""
        return self._brightness

    @property
    def humidity(self):
        """Return the relative humidity in percent, or None if no reading has been received yet."""
        return self._humidity

    @property
    def movement(self):
        if self._motion_sensor == 1:
            return True
        if self._sonic == 1:
            return True
        if self._motion_sensor == 0:
            return False
        if self._sonic == 0:
            return False

    @property
    def dry_contact_1_is_on(self):
        if self._dry_contact_1_status == 1:
            return True
        else:
            return False

    @property
    def dry_contact_2_is_on(self):
        if self._dry_contact_2_status == 1:
            return True
        else:
            return False

    @property
    def universal_switch_is_on(self):
        if self._universal_switch_status == 1:
            return True
        else:
            return False

    @property
    def single_channel_is_on(self):
        return self._channel_status is not None and self._channel_status > 0

    @property
    def single_channel_is_known(self):
        """Return whether the channel has reported its status yet."""
        return self._channel_status is not None

    @property
    def switch_status(self):
        if self._switch_status == 1:
            return True
        else:
            return False

    @property
    def device_identifier(self):
        return f"{self._device_address}-{self._universal_switch_number}-{self._channel_number}-{self._switch_number}"

    def _call_read_current_status_of_sensor(self, run_from_init=False):

        async def read_current_status_of_sensor():
            if run_from_init:
                await asyncio.sleep(5)
            await self.read_sensor_status()

        self._buspro.create_task(read_current_status_of_sensor())
