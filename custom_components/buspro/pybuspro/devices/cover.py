import asyncio
import logging
import time

from .control import _CoverControl, _ReadCoverStatus
from .device import Device
from ..helpers.enums import CoverState, CoverStatus, OperateCode

_LOGGER = logging.getLogger(__name__)

# An adjustable cover's position is only an estimate, so opening and closing
# settle just short of the ends. That keeps both directions usable in the UI if
# the estimate has drifted from the real position.
FULLY_OPEN = 99
FULLY_CLOSED = 1

_STATE_FROM_STATUS = {
    CoverStatus.OPEN.value: CoverState.OPENING,
    CoverStatus.CLOSE.value: CoverState.CLOSING,
}


class Cover(Device):
    """An open/close/stop cover channel.

    HDL only reports whether a cover is moving, never where it is. The state
    therefore follows the bus while the cover moves (including moves started
    from a wall button) and is unknown once it stops.
    """

    adjustable = False

    def __init__(self, buspro, device_address, channel_number, name=""):
        super().__init__(buspro, device_address, name)
        self._channel = channel_number
        self._state = CoverState.UNKNOWN
        self.register_telegram_received_cb(self._telegram_received_cb)
        self._call_read_current_status_of_channels(run_from_init=True)

    @property
    def device_identifier(self):
        return f"{self._device_address}-{self._channel}"

    @property
    def is_opening(self):
        return self._state == CoverState.OPENING

    @property
    def is_closing(self):
        return self._state == CoverState.CLOSING

    @property
    def is_closed(self):
        """Return whether the cover is closed, or None if that is unknown."""
        if self._state == CoverState.UNKNOWN:
            return None
        return self._state == CoverState.CLOSED

    @property
    def current_cover_position(self):
        """Return the position in percent, or None if that is unknown."""
        return None

    async def set_open(self):
        self._set_state(CoverState.OPENING)
        await self._send_command(CoverStatus.OPEN)

    async def set_close(self):
        self._set_state(CoverState.CLOSING)
        await self._send_command(CoverStatus.CLOSE)

    async def set_stop(self):
        self._set_state(CoverState.UNKNOWN)
        await self._send_command(CoverStatus.STOP)

    async def read_status(self):
        rcs = _ReadCoverStatus(self._buspro)
        rcs.subnet_id, rcs.device_id = self._device_address
        rcs.channel_number = self._channel
        await rcs.send()

    def _call_read_current_status_of_channels(self, run_from_init=False):

        async def read_current_status():
            if run_from_init:
                await asyncio.sleep(5)
            await self.read_status()

        asyncio.ensure_future(read_current_status(), loop=self._buspro.loop)

    def _telegram_received_cb(self, telegram):
        if telegram.operate_code not in (
            OperateCode.CurtainSwitchControlResponse,
            OperateCode.CurtainSwitchStatusResponse,
        ):
            return
        if len(telegram.payload) < 2 or telegram.payload[0] != self._channel:
            return
        self._handle_bus_status(telegram.payload[1])

    def _handle_bus_status(self, status):
        self._set_state(_STATE_FROM_STATUS.get(status, CoverState.UNKNOWN))

    def _set_state(self, state):
        self._state = state
        self._call_device_updated()

    async def _send_command(self, status):
        cc = _CoverControl(self._buspro)
        cc.subnet_id, cc.device_id = self._device_address
        cc.channel_number = self._channel
        cc.channel_status = status
        await cc.send()


class AdjustableCover(Cover):
    """A cover whose position is estimated from how long it has been moving.

    Only commands sent through this object move the estimate; status reports
    from the bus do not.
    """

    adjustable = True

    def __init__(self, buspro, device_address, channel_number, name="", opening_time=20):
        super().__init__(buspro, device_address, channel_number, name)
        self._opening_time = opening_time  # seconds for a full open or close
        self._state = CoverState.OPEN
        # The estimate moves from _start_position at _start_time to
        # _target_position, _travel_time seconds later.
        self._start_position = self._target_position = FULLY_CLOSED
        self._start_time = time.monotonic()
        self._travel_time = 0
        self._task = None  # finishes the current movement in the background

    @property
    def current_cover_position(self):
        elapsed = time.monotonic() - self._start_time
        if elapsed >= self._travel_time:
            return self._target_position
        distance = self._target_position - self._start_position
        return int(self._start_position + distance * elapsed / self._travel_time)

    async def set_open(self):
        travel_time = (100 - self.current_cover_position) / 100 * self._opening_time
        self._start_moving(CoverState.OPENING, FULLY_OPEN, travel_time)
        self._task = asyncio.create_task(self._settle_after(travel_time, CoverState.OPEN))
        await self._send_command(CoverStatus.OPEN)

    async def set_close(self):
        travel_time = self.current_cover_position / 100 * self._opening_time
        self._start_moving(CoverState.CLOSING, FULLY_CLOSED, travel_time)
        self._task = asyncio.create_task(self._settle_after(travel_time, CoverState.CLOSED))
        await self._send_command(CoverStatus.CLOSE)

    async def set_stop(self):
        self._settle(CoverState.OPEN, self.current_cover_position)
        await self._send_command(CoverStatus.STOP)

    async def set_position(self, position):
        """Close fully to reach a known position, then open for part of the way.

        This takes up to twice the opening time, so everything after the first
        command runs in the background, where any other command can cancel it.
        The two ends need no timing, so they are a plain close or open.
        """
        if position <= 0:
            await self.set_close()
            return
        if position >= 100:
            await self.set_open()
            return

        open_time = position / 100 * self._opening_time
        opening = position > self.current_cover_position
        self._start_moving(
            CoverState.OPENING if opening else CoverState.CLOSING,
            position,
            self._opening_time + open_time,
        )
        self._task = asyncio.create_task(self._finish_set_position(position, open_time))
        await self._send_command(CoverStatus.CLOSE)

    async def _finish_set_position(self, position, open_time):
        try:
            await asyncio.sleep(self._opening_time)
            await self._send_command(CoverStatus.OPEN)
            await asyncio.sleep(open_time)
            await self._send_command(CoverStatus.STOP)
        except Exception:
            # Nothing awaits this task, so log the error instead of losing it.
            _LOGGER.exception("Cover %s: setting the position failed", self.device_identifier)
        self._settle(CoverState.OPEN, position)

    async def _settle_after(self, delay, state):
        await asyncio.sleep(delay)
        self._settle(state, self._target_position)

    def _handle_bus_status(self, status):
        # Refresh the displayed estimate, but don't let the bus change it.
        self._call_device_updated()

    def _start_moving(self, state, target_position, travel_time):
        self._cancel_task()
        self._start_position = self.current_cover_position
        self._target_position = target_position
        self._start_time = time.monotonic()
        self._travel_time = travel_time
        self._set_state(state)

    def _settle(self, state, position):
        self._cancel_task()
        self._target_position = position
        self._travel_time = 0
        self._set_state(state)

    def _cancel_task(self):
        # A task that settles its own movement must not cancel itself.
        if self._task is not None and self._task is not asyncio.current_task():
            self._task.cancel()
        self._task = None
