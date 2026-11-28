"""Return the connected, selected A2DP playback PCM, if available."""
import asyncio
from pathlib import Path
import sys

APP = Path(__file__).resolve().parent
sys.path.insert(0, str(APP / "bluetooth-runtime"))
from dbus_next import Message, MessageType, Variant
from dbus_next.aio import MessageBus


async def selected_pcm():
    address = (APP / "a2dp/preferred-speaker").read_text().strip().upper()
    bus = await MessageBus(bus_address="unix:path=/run/rk3568-bluetooth/bus").connect()
    try:
        if "--connect" in sys.argv:
            await bus.call(Message(destination="org.bluez", path="/org/bluez/hci0",
                                   interface="org.freedesktop.DBus.Properties", member="Set", signature="ssv",
                                   body=["org.bluez.Adapter1", "Powered", Variant("b", True)]))
            path = "/org/bluez/hci0/dev_" + address.replace(":", "_")
            result = await bus.call(Message(destination="org.bluez", path=path, interface="org.bluez.Device1",
                                   member="ConnectProfile", signature="s",
                                   body=["0000110b-0000-1000-8000-00805f9b34fb"]))
            if result.message_type == MessageType.ERROR:
                print(result.error_name, result.body, file=sys.stderr)
        reply = await bus.call(Message(destination="org.bluealsa", path="/org/bluealsa",
                                       interface="org.freedesktop.DBus.ObjectManager",
                                       member="GetManagedObjects"))
        if reply.message_type != MessageType.METHOD_RETURN:
            return
        for interfaces in reply.body[0].values():
            pcm = interfaces.get("org.bluealsa.PCM1")
            if pcm and pcm["Transport"].value == "A2DP-source" and pcm["Mode"].value == "sink":
                if pcm["Device"].value.endswith("/dev_" + address.replace(":", "_")):
                    print("bluealsa:DEV=" + address + ",PROFILE=a2dp")
                    return
    finally:
        bus.disconnect()


if __name__ == "__main__":
    try:
        asyncio.run(asyncio.wait_for(selected_pcm(), timeout=8))
    except (OSError, asyncio.TimeoutError):
        pass
