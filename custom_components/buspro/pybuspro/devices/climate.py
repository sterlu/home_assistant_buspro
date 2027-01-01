"""Climate devices.

HDL has several unrelated ways to control climate. Each class below speaks one:

Climate       AC on a control panel              E3D8-E3DB without a zone
PanelHeating  heating zones on a control panel   E3D8-E3DB with a zone
FloorHeating  channels of a heating module       1C5C-1C5F
DlpHeating    the thermostat of a DLP panel      1944-1947

The three heating classes share one interface: is_on, mode, temperature,
target_temperature, valve_status, read_status() and control_status().
"""
import asyncio
import math
import struct
import time

from .control import (
    _ControlFloorHeatingStatus,
    _ReadFloorHeatingStatus,
    _ReadPanelAC,
    _ControlPanelAC,
    _ReadFloorHeatingStatusNew,
    _ControlFloorHeatingStatusNew,
    _ReadFloorHeatingTemperatureNew,
    _ReadFloorHeatingTemperatureLegacy,
)
from .device import Device
from ..helpers.enums import *
from ..helpers.generics import Generics


class ControlPanelAC:
    def __init__(self):
        self.status = None
        self.mode = None
        self.normal_temperature = None
        

class Climate(Device):
    def __init__(self, buspro, device_address, name=""):
        super().__init__(buspro, device_address, name)

        self._buspro = buspro
        self._device_address = device_address
        self._status = None             # On/Off
        self._mode= None
        self._current_temperature = None
        self._normal_temperature = None
        
        self.register_telegram_received_cb(self._telegram_received_cb)
        self._call_read_current_panel_status(run_from_init=True)
        self._call_read_current_panel_temp(run_from_init=True)

    def _telegram_received_cb(self, telegram):
        if telegram.operate_code == OperateCode.ReadPanelACResponse:
            if telegram.payload[0]==3:
                self._status = telegram.payload[1]
                self._mode = telegram.payload[1]
                self._call_device_updated()
            elif telegram.payload[0]==4:
                self._current_temperature = telegram.payload[1]
                self._normal_temperature = telegram.payload[1]
                self._call_device_updated()

        elif telegram.operate_code == OperateCode.ControlPanelACResponse:
            if telegram.payload[0]==3:
                self._status = telegram.payload[1]
                self._mode = telegram.payload[1]
                self._call_device_updated()
            elif telegram.payload[0]==4:
                self._current_temperature = telegram.payload[1]
                self._normal_temperature = telegram.payload[1]
                self._call_device_updated()

        elif telegram.operate_code == OperateCode.BroadcastTemperatureResponse:
            # channel_number = telegram.payload[0]
            self._current_temperature = telegram.payload[1]
            self._call_device_updated()

    async def read_status(self):
        rfhs = _ReadPanelAC(self._buspro)
        rfhs.subnet_id, rfhs.device_id = self._device_address
        rfhs.command=3 #read status on off
        await rfhs.send()

    async def read_temperature(self):
        rfhs = _ReadPanelAC(self._buspro)
        rfhs.subnet_id, rfhs.device_id = self._device_address
        rfhs.command=4 #read temperature
        await rfhs.send()

    # NOTE: the old _telegram_received_control_ac_status_cb echo-callback was
    # removed: it was registered on every control call, only unregistered when a
    # ReadPanelACResponse happened to arrive, and then RE-SENT a control telegram
    # to the panel. After N commands a single status poll re-fired N stale
    # callbacks, spamming the bus and flapping state. The panel already answers
    # ControlPanelACResponse, which _telegram_received_cb handles.

    async def control_ac_temperature(self, panel_status: ControlPanelAC):
        rfhs = _ControlPanelAC(self._buspro)
        rfhs.subnet_id, rfhs.device_id = self._device_address
        rfhs.command=4
        normal_temperature=None
        _current_temperature=None
        mode=None
        status=None
        if hasattr(panel_status, 'status'):
            if panel_status.status is not None:
                status = panel_status.status
                mode = panel_status.status
                command = 3
        if hasattr(panel_status, 'mode'):
            if panel_status.mode is not None:
                mode = panel_status.mode
                status=panel_status.mode
                command = 3
        if hasattr(panel_status, 'normal_temperature'):
            if panel_status.normal_temperature is not None:
                normal_temperature = panel_status.normal_temperature
                command = 4
        if hasattr(panel_status, '_current_temperature'):
            if panel_status._current_temperature is not None:
                _current_temperature = panel_status._current_temperature
                command = 4
        if normal_temperature is None:
            normal_temperature=_current_temperature

        if mode is None:
            mode=normal_temperature
        rfhs.mode=mode
        await rfhs.send()

    async def control_ac_status(self, panel_status: ControlPanelAC):
        rfhs = _ControlPanelAC(self._buspro)
        rfhs.subnet_id, rfhs.device_id = self._device_address
        rfhs.command=3
        normal_temperature=None
        _current_temperature=None
        if hasattr(panel_status, 'status'):
            if panel_status.status is not None:
                status = panel_status.status
                mode = panel_status.status
                command = 3
        if hasattr(panel_status, 'mode'):
            if panel_status.mode is not None:
                mode = panel_status.mode
                status=panel_status.mode
                command = 3
        if hasattr(panel_status, 'normal_temperature'):
            if panel_status.normal_temperature is not None:
                normal_temperature = panel_status.normal_temperature
                command = 4
        if hasattr(panel_status, '_current_temperature'):
            if panel_status._current_temperature is not None:
                _current_temperature = panel_status._current_temperature
                command = 4
        if normal_temperature is None:
            normal_temperature=_current_temperature

        if mode is None:
            mode=normal_temperature
        rfhs.mode=mode
        await rfhs.send()

    def _call_read_current_panel_status(self, run_from_init=False):

        async def read_current_panel_status():
            if run_from_init:
                await asyncio.sleep(5)

            rfhs = _ReadPanelAC(self._buspro)
            rfhs.subnet_id, rfhs.device_id = self._device_address
            rfhs.command=3
            await rfhs.send()

        self._buspro.create_task(read_current_panel_status())
    def _call_read_current_panel_temp(self, run_from_init=False):

        async def read_current_panel_temp():
            if run_from_init:
                await asyncio.sleep(5)

            rfhs = _ReadPanelAC(self._buspro)
            rfhs.subnet_id, rfhs.device_id = self._device_address
            rfhs.command=4
            await rfhs.send()

        self._buspro.create_task(read_current_panel_temp())
    @property
    def unit_of_measurement(self):
        generics = Generics()
        return generics.get_enum_value(TemperatureType, 0)

    @property
    def is_on(self):
        if self._status == 1:
            return True
        else:
            return False

    @property
    def mode(self):
        return self._mode

    @property
    def temperature(self):
        return self._current_temperature
    
    @property
    def target_temperature(self):
        return self._current_temperature

    @property
    def device_identifier(self):
        return f"{self._device_address}"


class FloorHeating(Device):
    def __init__(self, buspro, device_address, channel, name=""):
        super().__init__(buspro, device_address, name)
        self._buspro = buspro
        self._device_address = device_address
        self._channel = channel
        self._status = None
        self._mode = 1 # Normal
        self._target_temperature = None
        self._current_temperature = None
        self._valve_status = None
        
        self.register_telegram_received_cb(self._telegram_received_cb)
        self._call_read_current_status(run_from_init=True)

    def _telegram_received_cb(self, telegram):
        if telegram.operate_code in [OperateCode.ReadFloorHeatingStatusNewResponse, OperateCode.ControlFloorHeatingStatusNewResponse]:
            channel = telegram.payload[0]
            if channel == self._channel:
                work = telegram.payload[1]
                self._status = (work & 0x0F)
                self._mode = telegram.payload[3]
                self._target_temperature = telegram.payload[4]
                if len(telegram.payload) > 9:
                    self._valve_status = bool(telegram.payload[9])
                self._call_device_updated()

        elif telegram.operate_code == OperateCode.ReadFloorHeatingTemperatureNewResponse:
            channel = telegram.payload[0]
            if channel == self._channel:
                try:
                    self._current_temperature = struct.unpack('<f', bytes(telegram.payload[1:5]))[0]
                    self._call_device_updated()
                except Exception:
                    pass

        elif telegram.operate_code == OperateCode.ReadFloorHeatingTemperatureLegacyResponse:
            channel = telegram.payload[0]
            if channel == self._channel:
                raw_temp = telegram.payload[1]
                sign = -1 if (raw_temp >> 7) else 1
                self._current_temperature = sign * (raw_temp & 0x7F)
                self._call_device_updated()

    async def read_status(self):
        # Read floor heating channel status
        rfhs = _ReadFloorHeatingStatusNew(self._buspro)
        rfhs.subnet_id, rfhs.device_id = self._device_address
        rfhs.channel = self._channel
        await rfhs.send()

        # Read temperature (try new first)
        rfht = _ReadFloorHeatingTemperatureNew(self._buspro)
        rfht.subnet_id, rfht.device_id = self._device_address
        rfht.channel = self._channel
        await rfht.send()

        # Also send legacy read as fallback
        rfhl = _ReadFloorHeatingTemperatureLegacy(self._buspro)
        rfhl.subnet_id, rfhl.device_id = self._device_address
        rfhl.channel = self._channel
        await rfhl.send()

    async def control_status(self, status=None, mode=None, target_temperature=None):
        cfhs = _ControlFloorHeatingStatusNew(self._buspro)
        cfhs.subnet_id, cfhs.device_id = self._device_address
        cfhs.channel = self._channel
        
        # Use current values if not specified
        cfhs.work_status = status if status is not None else (self._status == 1)
        cfhs.mode = mode if mode is not None else self._mode
        
        target = target_temperature if target_temperature is not None else self._target_temperature
        if target is None:
            target = 25
        cfhs.temp_normal = int(target)
        cfhs.temp_day = int(target)
        cfhs.temp_night = int(target)
        cfhs.temp_away = int(target)
        
        await cfhs.send()

    def _call_read_current_status(self, run_from_init=False):
        async def read_current_status():
            if run_from_init:
                await asyncio.sleep(5)
            await self.read_status()

        self._buspro.create_task(read_current_status())

    @property
    def is_on(self):
        return self._status == 1

    @property
    def mode(self):
        return self._mode

    @property
    def temperature(self):
        return self._current_temperature
    
    @property
    def target_temperature(self):
        return self._target_temperature

    @property
    def valve_status(self):
        return self._valve_status

    @property
    def device_identifier(self):
        return f"{self._device_address}-{self._channel}"


class PanelHeating(Device):
    """One heating zone of a control panel that handles several zones.

    The panel announces changes made on the panel itself, but not setpoints set
    by other controllers such as the maintenance app, so it has to be polled too.

    The temperature is the one the panel shows for the zone. It can differ from
    what the sensor in the room reports. Pass the address and channel of that
    sensor to use its reading instead.
    """

    # A half degree is announced as two whole ones, up to 0.7 s apart.
    HALF_DEGREE_WINDOW_SECONDS = 2
    # How long the panel gets to apply a command before it is asked for the result.
    READ_BACK_DELAY_SECONDS = 5
    # After this many unanswered reads of the zone temperature, settle for the
    # thermometer inside the panel. That one is the same for every zone.
    MAX_UNANSWERED_READS = 2
    # Delay between zones, so that polling doesn't send everything at once.
    STAGGER_SECONDS = 0.2

    mode = None  # presets are not supported
    valve_status = None  # the panel doesn't report valves

    def __init__(self, buspro, device_address, zone, name="", sensor_address=None):
        super().__init__(buspro, device_address, name)
        self._zone = zone
        self._sensor_address = sensor_address  # ((subnet, device), channel) or None
        self._is_on = None
        self._heating_mode = None
        self._target_temperature = None
        self._current_temperature = None
        self._has_zone_temperature = False
        self._unanswered_reads = 0
        # Setting -> (value, time) as last announced by the panel
        self._announced = {}
        self._read_back_task = None

        self.register_telegram_received_cb(self._telegram_received_cb)
        if sensor_address is not None and sensor_address[0] != device_address:
            buspro.register_telegram_received_device_cb(
                self._telegram_received_cb, sensor_address[0])
        buspro.create_task(self._read_initial_status())

    def _telegram_received_cb(self, telegram):
        code = telegram.operate_code
        # Callbacks also get telegrams that others send to the panel, such as
        # the answers of room sensors. Those are not about this zone.
        from_panel = telegram.source_address == self._device_address
        to_panel = telegram.target_address == self._device_address

        if code in (OperateCode.ControlPanelACResponse, OperateCode.ReadPanelACResponse) and from_panel:
            self._handle_setting(telegram.payload, code == OperateCode.ControlPanelACResponse)
        elif code == OperateCode.ControlPanelAC and to_panel:
            self._handle_command(telegram.payload)
        elif code == OperateCode.ReadFloorHeatingTemperatureNewResponse and from_panel:
            self._handle_zone_temperature(telegram.payload)
        elif code in (
            OperateCode.ReadFloorHeatingTemperatureLegacyResponse,
            OperateCode.BroadcastTemperatureResponse,
        ):
            self._handle_measured_temperature(telegram)

    def _is_this_zone(self, payload):
        if len(payload) < 2:
            return False
        # Panels with a single zone leave it out.
        return (payload[2] if len(payload) > 2 else 1) == self._zone

    def _handle_setting(self, payload, announced):
        if not self._is_this_zone(payload):
            return
        setting, value = payload[:2]
        if announced:
            self._announced[setting] = (value, time.monotonic())

        if setting == PanelSetting.HEATING_POWER.value:
            self._is_on = value == 1
        elif setting == PanelSetting.HEATING_MODE.value:
            self._heating_mode = value
        elif setting == PanelSetting.HEATING_SETPOINT.value and not announced:
            # Reads round a half degree down. Keep the half if we know about it.
            if self._target_temperature != value + 0.5:
                self._target_temperature = value
        elif setting in (PanelSetting.HEATING_SETPOINT.value, PanelSetting.AC_HEAT_SETPOINT.value):
            self._handle_announced_setpoint()
        else:
            return
        self._call_device_updated()

    def _handle_announced_setpoint(self):
        """Combine the two values the panel announces when its setpoint changes.

        HEATING_SETPOINT is rounded up and AC_HEAT_SETPOINT is rounded down, so
        they differ by one for a half degree. They arrive in either order.
        """
        oldest = time.monotonic() - self.HALF_DEGREE_WINDOW_SECONDS
        upper, upper_time = self._announced.get(PanelSetting.HEATING_SETPOINT.value, (None, oldest - 1))
        lower, lower_time = self._announced.get(PanelSetting.AC_HEAT_SETPOINT.value, (None, oldest - 1))
        if upper_time < oldest:
            # Only the second value so far. The gateway sometimes drops a
            # telegram, so ask for the setpoint in case the first one is lost.
            self._schedule_read_back()
            return
        is_half = lower_time >= oldest and upper - lower == 1
        self._target_temperature = upper - 0.5 if is_half else upper

    def _handle_command(self, payload):
        """Follow commands from other controllers, as the panel doesn't announce the result."""
        if not self._is_this_zone(payload):
            return
        setting, value = payload[:2]
        if setting == PanelSetting.HEATING_POWER.value:
            self._is_on = value == 1
        elif setting == PanelSetting.HEATING_SETPOINT.value:
            self._target_temperature = value
        else:
            return
        self._call_device_updated()
        self._schedule_read_back()

    def _handle_zone_temperature(self, payload):
        """Handle the temperature the panel shows for a zone."""
        if self._sensor_address is not None or len(payload) < 5 or payload[0] != self._zone:
            return
        temperature = struct.unpack('<f', bytes(payload[1:5]))[0]
        if not -50 < temperature < 100:  # also rejects NaN
            return
        self._has_zone_temperature = True
        self._current_temperature = round(temperature, 1)
        self._call_device_updated()

    def _handle_measured_temperature(self, telegram):
        """Handle the reading of a room sensor or of the thermometer inside the panel."""
        address, channel = self._sensor_address or (self._device_address, self._zone)
        payload = telegram.payload
        if telegram.source_address != address or len(payload) < 2 or payload[0] != channel:
            return
        if self._sensor_address is None and (
                self._has_zone_temperature or self._unanswered_reads <= self.MAX_UNANSWERED_READS):
            return  # the temperature of the zone is better, or may still arrive
        # The sign is in the highest bit.
        temperature = -(payload[1] & 0x7F) if payload[1] & 0x80 else payload[1]
        if len(payload) >= 6:
            # Some devices add the same temperature as a float.
            precise = struct.unpack('<f', bytes(payload[2:6]))[0]
            if abs(precise - temperature) <= 1:
                temperature = round(precise, 1)
        self._current_temperature = temperature
        self._call_device_updated()

    async def _read_initial_status(self):
        await asyncio.sleep(5)
        await self.read_status()

    async def read_status(self):
        await asyncio.sleep((self._zone - 1) * self.STAGGER_SECONDS)
        await self._read_settings()
        if self._sensor_address is not None:
            await self._read_temperature(_ReadFloorHeatingTemperatureLegacy, *self._sensor_address)
            return
        await self._read_temperature(
            _ReadFloorHeatingTemperatureNew, self._device_address, self._zone)
        if not self._has_zone_temperature:
            self._unanswered_reads += 1
            if self._unanswered_reads > self.MAX_UNANSWERED_READS:
                await self._read_temperature(
                    _ReadFloorHeatingTemperatureLegacy, self._device_address, self._zone)

    async def _read_temperature(self, control_class, address, channel):
        rt = control_class(self._buspro)
        rt.subnet_id, rt.device_id = address
        rt.channel = channel
        await rt.send()

    async def _read_settings(self, skip_if_recent=True):
        for setting in (PanelSetting.HEATING_POWER, PanelSetting.HEATING_SETPOINT):
            rp = _ReadPanelAC(self._buspro)
            rp.subnet_id, rp.device_id = self._device_address
            rp.command = setting.value
            rp.zone = self._zone
            await rp.send(skip_if_recent)

    async def control_status(self, status=None, target_temperature=None):
        """Change only what is given. The panel takes whole degrees."""
        if status is not None:
            self._is_on = status
            await self._send_setting(PanelSetting.HEATING_POWER, 1 if status else 0)
        if target_temperature is not None:
            target = self._to_whole_degrees(target_temperature)
            self._target_temperature = target
            await self._send_setting(PanelSetting.HEATING_SETPOINT, target)
        self._call_device_updated()
        self._schedule_read_back()

    def _to_whole_degrees(self, temperature):
        """Round to a whole degree, and halves towards the current setpoint.

        One step up from 27.5 is then 28, and one step down is 27.
        """
        current = self._target_temperature
        if temperature % 1 == 0.5 and current is not None and temperature > current:
            return math.floor(temperature)
        return math.floor(temperature + 0.5)

    async def _send_setting(self, setting, value):
        cp = _ControlPanelAC(self._buspro)
        cp.subnet_id, cp.device_id = self._device_address
        cp.command = setting.value
        cp.mode = value
        cp.zone = self._zone
        await cp.send()

    def _schedule_read_back(self):
        """Ask the panel what it ended up with, in case a command was lost."""
        if self._read_back_task is not None:
            self._read_back_task.cancel()
        self._read_back_task = self._buspro.create_task(self._read_back())

    async def _read_back(self):
        await asyncio.sleep(self.READ_BACK_DELAY_SECONDS)
        await self._read_settings(skip_if_recent=False)

    @property
    def is_on(self):
        """Return whether the zone is on, or None if that is unknown."""
        return self._is_on

    @property
    def heating_mode(self):
        """Return whether the zone heats or cools, as a PanelHeatingMode value."""
        return self._heating_mode

    @property
    def temperature(self):
        return self._current_temperature

    @property
    def target_temperature(self):
        return self._target_temperature

    @property
    def device_identifier(self):
        return f"{self._device_address}-{self._zone}-panel_heating"


class DlpHeating(Device):
    """The built-in floor heating thermostat of a DLP panel.

    It only accepts all settings at once, so a change first reads the current
    settings and is sent when those arrive.
    """

    # A change that waited longer than this is dropped instead of sent late.
    PENDING_TIMEOUT_SECONDS = 10

    _FIELDS = (
        'temperature_type', 'status', 'mode',
        'normal_temperature', 'day_temperature', 'night_temperature', 'away_temperature',
    )
    _TEMPERATURE_FIELD = {
        TemperatureMode.Normal.value: 'normal_temperature',
        TemperatureMode.Day.value: 'day_temperature',
        TemperatureMode.Night.value: 'night_temperature',
        TemperatureMode.Away.value: 'away_temperature',
    }

    valve_status = None  # not reported

    def __init__(self, buspro, device_address, name=""):
        super().__init__(buspro, device_address, name)
        self._settings = {}
        self._current_temperature = None
        self._pending = {}
        self._pending_time = 0

        self.register_telegram_received_cb(self._telegram_received_cb)
        buspro.create_task(self._read_initial_status())

    def _telegram_received_cb(self, telegram):
        if telegram.source_address != self._device_address:
            return
        payload = telegram.payload

        if telegram.operate_code == OperateCode.ReadFloorHeatingStatusResponse and len(payload) >= 8:
            self._current_temperature = payload[1]
            self._settings = dict(zip(self._FIELDS, [payload[0]] + payload[2:8]))
            self._send_pending()
        elif telegram.operate_code == OperateCode.ControlFloorHeatingStatusResponse and len(payload) >= 8:
            # payload[0] tells whether the change succeeded
            self._settings = dict(zip(self._FIELDS, payload[1:8]))
        elif telegram.operate_code == OperateCode.BroadcastTemperatureResponse and len(payload) >= 2:
            self._current_temperature = payload[1]
        else:
            return
        self._call_device_updated()

    async def _read_initial_status(self):
        await asyncio.sleep(5)
        await self.read_status()

    async def read_status(self, skip_if_recent=True):
        rfhs = _ReadFloorHeatingStatus(self._buspro)
        rfhs.subnet_id, rfhs.device_id = self._device_address
        await rfhs.send(skip_if_recent)

    async def control_status(self, status=None, mode=None, target_temperature=None):
        """Change only what is given. The temperature is that of the active mode."""
        if time.monotonic() - self._pending_time > self.PENDING_TIMEOUT_SECONDS:
            self._pending = {}
        if status is not None:
            self._pending['status'] = 1 if status else 0
        if mode is not None:
            self._pending['mode'] = mode
        if target_temperature is not None:
            self._pending['target_temperature'] = int(target_temperature)
        self._pending_time = time.monotonic()
        await self.read_status(skip_if_recent=False)

    def _send_pending(self):
        pending, self._pending = self._pending, {}
        if not pending or time.monotonic() - self._pending_time > self.PENDING_TIMEOUT_SECONDS:
            return
        target_temperature = pending.pop('target_temperature', None)
        self._settings.update(pending)
        if target_temperature is not None:
            self._settings[self._active_temperature_field] = target_temperature

        cfhs = _ControlFloorHeatingStatus(self._buspro)
        cfhs.subnet_id, cfhs.device_id = self._device_address
        for field, value in self._settings.items():
            setattr(cfhs, field, value)
        self._buspro.create_task(cfhs.send())

    @property
    def _active_temperature_field(self):
        # The timer mode has no temperature of its own.
        return self._TEMPERATURE_FIELD.get(self.mode, 'normal_temperature')

    @property
    def is_on(self):
        """Return whether the heating is on, or None if that is unknown."""
        status = self._settings.get('status')
        return None if status is None else status == 1

    @property
    def mode(self):
        return self._settings.get('mode')

    @property
    def temperature(self):
        return self._current_temperature

    @property
    def target_temperature(self):
        return self._settings.get(self._active_temperature_field)

    @property
    def device_identifier(self):
        return f"{self._device_address}-dlp_heating"
