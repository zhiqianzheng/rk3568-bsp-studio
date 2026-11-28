"""Bluetooth settings, discovery and pairing through the board's BlueZ service."""

import asyncio
from pathlib import Path
import re
import sys

sys.path.insert(0, str(Path(__file__).resolve().parent / "bluetooth-runtime"))
from dbus_next import DBusError, Message, MessageType, Variant
from dbus_next.aio import MessageBus
from dbus_next.service import ServiceInterface, method
from PyQt5.QtCore import QObject, QTimer, pyqtProperty, pyqtSignal, pyqtSlot

BLUEZ = "org.bluez"
ADAPTER = BLUEZ + ".Adapter1"
DEVICE = BLUEZ + ".Device1"
AGENT = "/org/rk3568/PairingAgent"
PROPERTIES = "org.freedesktop.DBus.Properties"
MANAGER = "org.freedesktop.DBus.ObjectManager"
BUS = "unix:path=/run/rk3568-bluetooth/bus"


class PairingAgent(ServiceInterface):
    def __init__(self, controller):
        super().__init__(BLUEZ + ".Agent1")
        self.controller = controller

    @method()
    def Release(self):
        self.controller.clear_prompt()

    @method()
    def Cancel(self):
        self.controller.clear_prompt()

    @method()
    async def RequestConfirmation(self, device: "o", passkey: "u"):
        await self.controller.ask(device, "confirm", f"确认两台设备都显示 {passkey:06d}")

    @method()
    async def RequestAuthorization(self, device: "o"):
        await self.controller.ask(device, "confirm", "允许此设备配对？")

    @method()
    async def AuthorizeService(self, device: "o", uuid: "s"):
        await self.controller.ask(device, "confirm", "允许此设备访问蓝牙服务？")

    @method()
    async def RequestPinCode(self, device: "o") -> "s":
        return await self.controller.ask(device, "pin", "输入对方设备要求的 PIN")

    @method()
    async def RequestPasskey(self, device: "o") -> "u":
        return int(await self.controller.ask(device, "passkey", "输入对方设备显示的数字"))

    @method()
    def DisplayPinCode(self, device: "o", pincode: "s"):
        self.controller.show_prompt(device, "display", f"请在对方设备输入 {pincode}")

    @method()
    def DisplayPasskey(self, device: "o", passkey: "u", entered: "q"):
        self.controller.show_prompt(device, "display", f"请在对方设备输入 {passkey:06d}（已输入 {entered} 位）")


class BluetoothSettings(QObject):
    changed = pyqtSignal()

    def __init__(self):
        super().__init__()
        self.loop = asyncio.new_event_loop()
        self.bus = None
        self.objects = {}
        self.seen = set()
        self.adapter = ""
        self.active = False
        self.scanning = False
        self.changing = False
        self.pairing = ""
        self.prompt = {}
        self.prompt_device = ""
        self.answer = None
        self.message = ""
        self.timer = QTimer(self, interval=30)
        self.timer.timeout.connect(self.advance)
        self.timer.start()
        self.scan_timer = QTimer(self, interval=18000, singleShot=True)
        self.scan_timer.timeout.connect(self.stop_scan)
        self.loop.create_task(self.initialize())

    def advance(self):
        self.loop.call_soon(self.loop.stop)
        self.loop.run_forever()

    @pyqtProperty("QVariantMap", notify=changed)
    def state(self):
        adapter = self.objects.get(self.adapter, {}).get(ADAPTER, {})
        devices = []
        for path, interfaces in self.objects.items():
            dev = interfaces.get(DEVICE)
            if not dev or dev.get("Adapter") != self.adapter or (path not in self.seen and not dev.get("Paired")):
                continue
            devices.append(dict(path=path, name=dev.get("Name", ""), address=dev.get("Address", ""),
                                rssi=dev.get("RSSI"), connected=dev.get("Connected", False), paired=dev.get("Paired", False)))
        devices.sort(key=lambda dev: (not dev["connected"], not dev["paired"], not dev["name"], -(dev["rssi"] or -127)))
        return dict(adapter=self.adapter.rsplit("/", 1)[-1], name=adapter.get("Alias", ""),
                    powered=adapter.get("Powered", False), discoverable=adapter.get("Discoverable", False),
                    busy=self.changing, scanning=self.scanning, pairing=bool(self.pairing),
                    message=self.message, devices=devices, prompt=self.prompt)

    async def call(self, path, interface, member, signature="", body=None, dest=BLUEZ):
        result = await self.bus.call(Message(destination=dest, path=path, interface=interface,
                                             member=member, signature=signature, body=body or []))
        if result.message_type == MessageType.ERROR:
            raise DBusError(result.error_name, result.body[0] if result.body else "")
        return result.body

    async def initialize(self):
        for _ in range(20):
            try:
                self.bus = await MessageBus(bus_address=BUS).connect()
                self.bus.export(AGENT, PairingAgent(self))
                for interface in (MANAGER, PROPERTIES):
                    await self.call("/org/freedesktop/DBus", "org.freedesktop.DBus", "AddMatch", "s",
                                    [f"type='signal',sender='{BLUEZ}',interface='{interface}'"],
                                    "org.freedesktop.DBus")
                self.bus.add_message_handler(self.on_signal)
                objects, = await self.call("/", MANAGER, "GetManagedObjects")
                for path, interfaces in objects.items():
                    self.add_object(path, interfaces)
                path = "/org/bluez"
                await self.call(path, BLUEZ + ".AgentManager1", "RegisterAgent", "os", [AGENT, "KeyboardDisplay"])
                await self.call(path, BLUEZ + ".AgentManager1", "RequestDefaultAgent", "o", [AGENT])
                self.message = ""
                self.changed.emit()
                return
            except (OSError, DBusError, EOFError):
                if self.bus:
                    self.bus.disconnect()
                    self.bus = None
                await asyncio.sleep(0.5)
        self.message = "蓝牙服务未就绪"
        self.changed.emit()

    def add_object(self, path, interfaces):
        self.objects.setdefault(path, {}).update({
            interface: {name: value.value for name, value in props.items()}
            for interface, props in interfaces.items()
        })
        if ADAPTER in interfaces and not self.adapter:
            self.adapter = path
        if DEVICE in interfaces and self.scanning:
            self.seen.add(path)

    def on_signal(self, msg):
        if msg.message_type != MessageType.SIGNAL:
            return
        if msg.interface == MANAGER and msg.member == "InterfacesAdded":
            self.add_object(*msg.body)
        elif msg.interface == MANAGER and msg.member == "InterfacesRemoved":
            path, interfaces = msg.body
            props = self.objects.get(path, {})
            for interface in interfaces:
                props.pop(interface, None)
            if not props:
                self.objects.pop(path, None)
                self.seen.discard(path)
            if path == self.adapter and ADAPTER in interfaces:
                self.adapter = next((key for key, value in self.objects.items() if ADAPTER in value), "")
        elif msg.interface == PROPERTIES and msg.member == "PropertiesChanged":
            interface, values, invalidated = msg.body
            if interface not in (ADAPTER, DEVICE):
                return
            props = self.objects.setdefault(msg.path, {}).setdefault(interface, {})
            props.update({name: value.value for name, value in values.items()})
            for name in invalidated:
                props.pop(name, None)
            if self.scanning and interface == DEVICE and ("RSSI" in values or "Name" in values):
                self.seen.add(msg.path)
            if interface == DEVICE and props.get("Paired") and "Paired" in values and msg.path == self.prompt_device:
                self.clear_prompt()
        else:
            return
        self.changed.emit()

    @pyqtSlot(bool)
    def set_active(self, active):
        self.active = active
        if not active:
            self.stop_scan()
            self.cancel_pairing()

    def change(self, update, failure):
        if not self.adapter or self.changing or self.pairing:
            update.close()
            return
        self.changing = True
        self.changed.emit()
        self.loop.create_task(self.run_change(update, failure))

    async def run_change(self, update, failure):
        try:
            await update
        except (DBusError, OSError, EOFError, asyncio.TimeoutError) as error:
            print(f"Bluetooth: {error}", flush=True)
            self.message = failure
        finally:
            self.changing = False
            self.changed.emit()

    async def set_property(self, name, variant, message):
        await asyncio.wait_for(self.call(self.adapter, PROPERTIES, "Set", "ssv", [ADAPTER, name, variant]), 8)
        self.message = message

    @pyqtSlot(bool)
    def set_power(self, enabled):
        if not enabled:
            self.scan_timer.stop()
            self.scanning = False
        self.change(self.set_property("Powered", Variant("b", enabled), ""), "蓝牙开关操作失败")

    @pyqtSlot(str)
    def rename(self, name):
        name = name.strip()
        if not 1 <= len(name.encode()) <= 248 or not name.isprintable():
            self.message = "请输入有效的蓝牙名称"
            self.changed.emit()
            return
        self.change(self.set_property("Alias", Variant("s", name), "蓝牙名称已保存"), "蓝牙名称保存失败")

    @pyqtSlot(bool)
    def set_discoverable(self, enabled):
        self.change(self.update_discoverable(enabled), "无法修改可发现状态")

    async def update_discoverable(self, enabled):
        if enabled:
            await self.set_property("Pairable", Variant("b", True), "")
        await self.set_property("Discoverable", Variant("b", enabled), "")
        if not enabled:
            await self.set_property("Pairable", Variant("b", False), "")

    @pyqtSlot()
    def scan(self):
        self.change(self.start_discovery(), "扫描启动失败，请重试")

    async def start_discovery(self):
        self.seen.clear()
        self.scanning = True
        self.message = "正在扫描附近蓝牙设备…"
        self.changed.emit()
        try:
            await self.call(self.adapter, ADAPTER, "SetDiscoveryFilter", "a{sv}",
                            [{"Transport": Variant("s", "auto"), "DuplicateData": Variant("b", False)}])
            await self.call(self.adapter, ADAPTER, "StartDiscovery")
        except (DBusError, OSError, EOFError):
            self.scanning = False
            raise
        if self.active:
            self.scan_timer.start()
        else:
            await self.end_discovery()

    @pyqtSlot()
    def stop_scan(self):
        if self.scanning and not self.changing:
            self.change(self.end_discovery(), "无法停止扫描")

    async def end_discovery(self):
        self.scan_timer.stop()
        self.scanning = False
        try:
            await self.call(self.adapter, ADAPTER, "StopDiscovery")
        finally:
            self.message = ""

    @pyqtSlot(str)
    def pair(self, path):
        if self.changing or self.pairing or path not in self.objects or not self.state["powered"]:
            return
        self.pairing = path
        self.message = "正在配对…"
        self.changed.emit()
        self.loop.create_task(self.pair_device(path))

    async def pair_device(self, path):
        try:
            if self.scanning:
                await self.end_discovery()
            self.message = "正在配对…"
            self.changed.emit()
            await asyncio.wait_for(self.call(path, DEVICE, "Pair"), 65)
            self.message = "配对成功"
        except (DBusError, OSError, EOFError, asyncio.TimeoutError) as error:
            print(f"Bluetooth pairing: {error}", flush=True)
            self.message = "配对未完成，请确认对方处于配对模式后重试"
        finally:
            self.pairing = ""
            self.clear_prompt()

    @pyqtSlot()
    def cancel_pairing(self):
        path = self.pairing or self.prompt_device
        if path and not self.answer:
            self.loop.create_task(self.abort_pairing(path))
        self.clear_prompt()

    async def abort_pairing(self, path):
        try:
            await self.call(path, DEVICE, "CancelPairing")
        except DBusError:
            self.clear_prompt()

    def show_prompt(self, path, mode, instruction):
        device = self.objects.get(path, {}).get(DEVICE, {})
        self.prompt = dict(mode=mode, instruction=instruction,
                           device=device.get("Name") or device.get("Address") or "蓝牙设备")
        self.prompt_device = path
        self.changed.emit()

    async def ask(self, path, mode, instruction):
        if not self.active or self.answer is not None:
            raise DBusError(BLUEZ + ".Error.Rejected", "Open Bluetooth settings to approve pairing")
        self.answer = self.loop.create_future()
        self.show_prompt(path, mode, instruction)
        try:
            answer = await self.answer
            if answer is None:
                raise DBusError(BLUEZ + ".Error.Rejected", "Pairing rejected")
            return answer
        finally:
            self.answer = None
            self.prompt = {}
            self.prompt_device = ""
            self.changed.emit()

    @pyqtSlot(bool, str)
    def answer_prompt(self, accept, pin):
        if not self.answer or self.answer.done():
            return
        mode = self.prompt["mode"]
        if accept and mode == "pin" and not re.fullmatch(r"[A-Za-z0-9]{1,16}", pin):
            return
        if accept and mode == "passkey" and not re.fullmatch(r"[0-9]{1,6}", pin):
            return
        self.answer.set_result(pin if accept else None)

    def clear_prompt(self):
        if self.answer and not self.answer.done():
            self.answer.set_result(None)
        self.prompt = {}
        self.prompt_device = ""
        self.changed.emit()

    def shutdown(self):
        self.timer.stop()
        self.scan_timer.stop()
        if self.bus:
            self.bus.disconnect()
        tasks = asyncio.all_tasks(self.loop)
        for task in tasks:
            task.cancel()
        if tasks:
            self.loop.run_until_complete(asyncio.wait(tasks))
        self.loop.close()
