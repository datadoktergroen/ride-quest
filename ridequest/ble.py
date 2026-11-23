"""Bluetooth: find the trainer and Zwift controllers, keep them connected, feed the hub."""
from __future__ import annotations

import asyncio
import logging
from pathlib import Path
from typing import TYPE_CHECKING

from bleak import BleakClient, BleakScanner
from bleak.exc import BleakError

from . import protocol as p

if TYPE_CHECKING:
    from .hub import Hub

log = logging.getLogger("ble")

# Every controller message, for decoding unknown formats: ~/.ride-quest/raw.log
raw_log = logging.getLogger("raw")
raw_log.propagate = False
raw_log.setLevel(logging.INFO)
_raw_path = Path.home() / ".ride-quest" / "raw.log"
_raw_path.parent.mkdir(parents=True, exist_ok=True)
_h = logging.FileHandler(_raw_path)
_h.setFormatter(logging.Formatter("%(asctime)s.%(msecs)03d %(message)s", "%H:%M:%S"))
raw_log.addHandler(_h)

# Trainer samples with timestamps, to compare how fast power and cadence react:
# ~/.ride-quest/trainer.log
trainer_log = logging.getLogger("trainer")
trainer_log.propagate = False
trainer_log.setLevel(logging.INFO)
_t = logging.FileHandler(_raw_path.parent / "trainer.log")
_t.setFormatter(logging.Formatter("%(asctime)s.%(msecs)03d %(message)s", "%H:%M:%S"))
trainer_log.addHandler(_t)

TRAINER_SERVICES = {p.FTMS_SERVICE, p.CPS_SERVICE}
CONTROLLER_NAME_PREFIXES = ("zwift ride", "zwift play", "zwift click", "sf2")


def _looks_like_trainer(name: str, uuids: set[str]) -> bool:
    return bool(uuids & TRAINER_SERVICES)


def _looks_like_controller(name: str, uuids: set[str]) -> bool:
    return bool(uuids & p.ZWIFT_SERVICES) or name.lower().startswith(CONTROLLER_NAME_PREFIXES)


class BleManager:
    """Scans until it has a trainer and at least one controller; reconnects on drop."""

    def __init__(self, hub: "Hub"):
        self.hub = hub
        self.links: dict[str, asyncio.Task] = {}  # address -> task

    async def run(self):
        while True:
            try:
                await self._scan_once()
            except BleakError as e:
                self.hub.set_ble_status(f"Bluetooth error: {e}")
                log.warning("scan failed: %s", e)
            # Scan fast until a trainer is up, then slowly to pick up (re)woken controllers.
            await asyncio.sleep(15 if self.hub.trainer_connected() else 3)

    async def _scan_once(self):
        cfg = self.hub.config
        self.hub.set_ble_status("Scanning…")
        found = await BleakScanner.discover(timeout=4.0, return_adv=True)
        seen = []
        for address, (device, adv) in found.items():
            name = adv.local_name or device.name or ""
            uuids = {u.lower() for u in adv.service_uuids}
            is_trainer = _looks_like_trainer(name, uuids)
            is_ctrl = _looks_like_controller(name, uuids)
            if not (is_trainer or is_ctrl):
                continue
            if is_trainer and cfg["trainer_name_filter"].lower() not in name.lower():
                is_trainer = False
            if is_ctrl and cfg["controller_name_filter"].lower() not in name.lower():
                is_ctrl = False
            if is_trainer and self.hub.trainer_connected():
                is_trainer = False  # one trainer is enough
            if not (is_trainer or is_ctrl):
                continue
            seen.append(name or address)
            task = self.links.get(address)
            if task is None or task.done():
                self.links[address] = asyncio.create_task(DeviceLink(self.hub, device, name).run())
        connected = [self.hub.trainer["name"]] if self.hub.trainer else []
        connected += [c["name"] for c in self.hub.controllers.values() if c["name"] not in connected]
        if connected:
            self.hub.set_ble_status(f"Connected: {', '.join(connected)}")
        else:
            self.hub.set_ble_status("Scanning… (wake the trainer: pedal; wake controllers: press a button)")


class DeviceLink:
    """One BLE connection. A device may act as trainer, controller, or both."""

    def __init__(self, hub: "Hub", device, name: str):
        self.hub = hub
        self.device = device
        self.name = name or device.address
        self.addr = device.address
        self.pressed: set[str] = set()
        self.client: BleakClient | None = None

    async def run(self):
        done = asyncio.Event()
        try:
            async with BleakClient(self.device, disconnected_callback=lambda _c: done.set(), timeout=15) as client:
                self.client = client
                roles = await self._setup(client)
                if not roles:
                    log.info("%s: no usable services", self.name)
                    return
                log.info("%s connected as %s", self.name, "+".join(roles))
                await done.wait()
        except (BleakError, asyncio.TimeoutError, OSError) as e:
            log.warning("%s: %s", self.name, str(e) or type(e).__name__ + " (no answer within 15 s)")
        finally:
            for b in list(self.pressed):
                self.hub.on_device_button(self.addr, b, False)
            self.pressed.clear()
            self.hub.device_gone(self.addr)
            self.client = None

    async def _setup(self, client: BleakClient) -> list[str]:
        uuids = {s.uuid.lower() for s in client.services}
        chars = {c.uuid.lower(): c for s in client.services for c in s.characteristics}
        roles = []

        # Trainer: prefer FTMS (gives cadence and lets us set resistance), fall back to CPS.
        if p.FTMS_INDOOR_BIKE_DATA in chars and not self.hub.trainer_connected():
            await client.start_notify(p.FTMS_INDOOR_BIKE_DATA, self._on_ftms)
            can_control = False
            if p.FTMS_CONTROL_POINT in chars:
                try:
                    await client.start_notify(p.FTMS_CONTROL_POINT, lambda _c, _d: None)
                    await client.write_gatt_char(p.FTMS_CONTROL_POINT, p.ftms_request_control(), response=True)
                    can_control = True
                except BleakError as e:
                    log.info("%s: no FTMS control (%s)", self.name, e)
            self.hub.trainer_attached(self.addr, self.name, self if can_control else None)
            roles.append("trainer(FTMS)")
        elif p.CPS_MEASUREMENT in chars and not self.hub.trainer_connected():
            await client.start_notify(p.CPS_MEASUREMENT, self._on_cps)
            self.hub.trainer_attached(self.addr, self.name, None)
            roles.append("trainer(CPS)")

        # Controller: subscribe, then say hello so it starts streaming button state.
        if (uuids & p.ZWIFT_SERVICES) and p.ZWIFT_ASYNC in chars:
            await client.start_notify(p.ZWIFT_ASYNC, self._on_ctrl)
            if p.ZWIFT_SYNC_TX in chars:
                await client.start_notify(p.ZWIFT_SYNC_TX, self._on_sync)
            if p.ZWIFT_SYNC_RX in chars:
                rx = chars[p.ZWIFT_SYNC_RX]
                await client.write_gatt_char(rx, p.RIDE_ON, response="write" in rx.properties)
            self.hub.controller_attached(self.addr, self.name)
            roles.append("controller")
        return roles

    async def set_grade(self, grade: float):
        if self.client and self.client.is_connected:
            await self.client.write_gatt_char(p.FTMS_CONTROL_POINT, p.ftms_set_grade(grade), response=True)

    # --- notification handlers (run on the asyncio loop) ---

    def _on_ftms(self, _c, data: bytearray):
        power, cadence = p.parse_ftms_indoor_bike(bytes(data))
        trainer_log.info("FTMS power=%s cadence=%s", power, cadence)
        if power is not None:
            self.hub.on_power(power, cadence)

    def _on_cps(self, _c, data: bytearray):
        power = p.parse_cps_measurement(bytes(data))
        if power is not None:
            self.hub.on_power(power, None)

    def _on_sync(self, _c, data: bytearray):
        raw_log.info("%s %s SYNC %s", self.addr[:8], self.name, bytes(data).hex(" "))
        self.hub.raw(self.name, "sync", bytes(data))

    def _on_ctrl(self, _c, data: bytearray):
        data = bytes(data)
        kind, pressed, battery = p.decode_controller(data)
        if data[:1] != bytes([p.MSG_TRAINER_DATA]):
            raw_log.info("%s %s %s", self.addr[:8], self.name, data.hex(" "))
        else:
            trainer_log.info("ZWIFT %s", data.hex(" "))
        if battery is not None:
            self.hub.controller_battery(self.addr, battery)
        if pressed is None:
            if kind not in ("keepalive", "battery"):
                self.hub.raw(self.name, kind, data)
            return
        for b in pressed - self.pressed:
            self.hub.on_device_button(self.addr, b, True)
        for b in self.pressed - pressed:
            self.hub.on_device_button(self.addr, b, False)
        self.pressed = pressed
