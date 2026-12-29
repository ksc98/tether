"""Event-driven iPhone clipboard bridge. Never persist or log selection data."""
import asyncio
import base64
import io
import json
import logging
import os
from contextlib import AsyncExitStack
from pathlib import Path

from PIL import Image
from pymobiledevice3.remote.core_device.pasteboard_service import (
    PASTEBOARD_CHANGED_NOTIFICATION, POLICY_ALL_PROMISED, POLICY_PROMISE_SECONDARY,
    PasteboardContent, PasteboardService, data_item, text_item,
)
from pymobiledevice3.services.notification_proxy import NotificationProxyService

from device import connect, usb, wifi

MAX_IMAGE = 32 * 1024 * 1024
MAX_LINE = 16 * 1024 * 1024
CHUNK = 512 * 1024


def change(snapshot):
    meta = snapshot["pasteboard"]["metadata"]
    return meta["nonce"], meta["changeCount"]


def selection(snapshot):
    """Read the primary representation only. Resolving every Notes type can stall iOS."""
    items = snapshot["pasteboard"]["items"]
    if any("org.nspasteboard.ConcealedType" in i["types"] for i in items):
        return None
    content = PasteboardContent.from_snapshot(snapshot)
    if content.image:
        if len(content.image) > MAX_IMAGE:
            return None
        if content.image.startswith(b"\x89PNG\r\n\x1a\n"):
            return content.image
        try:
            with Image.open(io.BytesIO(content.image), formats=["JPEG", "TIFF", "GIF", "WEBP"]) as im:
                if im.width * im.height > 40_000_000:
                    return None
                buf = io.BytesIO()
                im.convert("RGBA").save(buf, "PNG", compress_level=1)
                return buf.getvalue() if buf.tell() <= MAX_IMAGE else None
        except (OSError, ValueError, Image.DecompressionBombError):
            return None
    if content.text:
        return content.text
    for item in items:
        url = item["data"].get("public.url", {}).get("data")
        if isinstance(url, bytes):
            return url.decode("utf-8", errors="replace")
    return None


def packet(action, **fields):
    return json.dumps(dict(command="devlink", action=action, **fields), ensure_ascii=False).encode() + b"\n"


async def desktop_copy(reader, event):
    if event["command"] == "skip":
        return event["revision"], None
    if event["command"] == "text":
        return event["revision"], event["content"]
    if event["command"] != "file_start" or not 0 < event["size"] <= MAX_IMAGE:
        raise ValueError("invalid clipboard frame")
    image = bytearray()
    while True:
        part = json.loads(await reader.readline())
        if part["transfer_id"] != event["transfer_id"]:
            raise ValueError("interleaved transfers")
        if part["command"] == "file_end":
            if len(image) != event["size"]:
                raise ValueError("incomplete selection")
            return event["revision"], bytes(image)
        if part["command"] != "file_chunk":
            raise ValueError("unknown frame")
        image.extend(base64.b64decode(part["data"], validate=True))
        if len(image) > event["size"]:
            raise ValueError("oversize selection")


class Bridge:
    def __init__(self, device, reader, writer):
        self.device = device
        self.reader = reader
        self.writer = writer
        self.revision = 0
        self.seen = None
        self.pending = None
        self.wake = asyncio.Event()

    async def desktop_events(self):
        while line := await self.reader.readline():
            event = json.loads(line)
            if event["command"] == "devlink":
                # A rejected commit lost a race with a newer desktop selection.
                continue
            self.revision, self.pending = await desktop_copy(self.reader, event)
            self.wake.set()
        raise ConnectionError("daemon disconnected")

    async def phone_events(self, notifications):
        async for event in notifications.receive_notification():
            if event.get("Name") == PASTEBOARD_CHANGED_NOTIFICATION:
                self.wake.set()
            elif event.get("Command") == "ProxyDeath":
                break
        raise ConnectionError("notification stream ended")

    async def send_desktop(self, content, revision):
        if isinstance(content, str):
            line = packet("text", content=content, revision=revision)
            if len(line) >= MAX_LINE:
                return
            self.writer.write(line)
        else:
            self.writer.write(packet("start", size=len(content)))
            for offset in range(0, len(content), CHUNK):
                block = base64.b64encode(content[offset:offset + CHUNK]).decode("ascii")
                self.writer.write(packet("chunk", data=block))
                await self.writer.drain()
            self.writer.write(packet("finish", revision=revision))
        await self.writer.drain()

    async def sync(self):
        # Serialize device requests. A SET reply identifies the exact change
        # we caused, even if the notification arrived before the reply.
        if self.pending is not None:
            content, self.pending = self.pending, None
            item = text_item(content) if isinstance(content, str) else data_item("public.png", content)
            self.seen = change(await self.device.set([item]))
            return

        revision = self.revision
        state = await self.device.get(data_policy=POLICY_ALL_PROMISED)
        if change(state) == self.seen:
            return
        snapshot = await self.device.get(data_policy=POLICY_PROMISE_SECONDARY)
        self.seen = change(snapshot)
        content = await asyncio.to_thread(selection, snapshot)
        if content and revision == self.revision:
            await self.send_desktop(content, revision)

    async def run(self, notifications):
        async with asyncio.TaskGroup() as group:
            group.create_task(self.desktop_events())
            group.create_task(self.phone_events(notifications))
            while True:
                try:
                    await asyncio.wait_for(self.wake.wait(), 15)
                except TimeoutError:
                    # Check liveness and recover missed notifications without
                    # fetching clipboard contents when the counter is unchanged.
                    pass
                self.wake.clear()
                async with asyncio.timeout(30):
                    await self.sync()


async def session(serial, transport):
    async with AsyncExitStack() as stack:
        rsd, local = await connect(stack, serial, transport)
        name = "Wi-Fi" if local else "USB"
        async with asyncio.timeout(10):
            reader, writer = await asyncio.open_unix_connection(
                Path(os.environ["XDG_RUNTIME_DIR"]) / "tether/tetherd.sock", limit=MAX_LINE)
            stack.callback(writer.close)

            async def register(action):
                writer.write(packet(action, transport=name, local=local))
                await writer.drain()
                while True:
                    reply = json.loads(await reader.readline())
                    if reply["command"] == "devlink":
                        if not reply["ok"]:
                            raise PermissionError("sharing unavailable")
                        return

            await register("check")
            notifications = await stack.enter_async_context(NotificationProxyService(rsd))
            await notifications.notify_register_dispatch(PASTEBOARD_CHANGED_NOTIFICATION)
            device = await stack.enter_async_context(PasteboardService(rsd))
            bridge = Bridge(device, reader, writer)
            bridge.seen = change(await device.get(data_policy=POLICY_ALL_PROMISED))
            await register("open")
        print(f"Developer clipboard connected over {name}", flush=True)
        await bridge.run(notifications)


async def main():
    serial = (Path(os.environ.get("XDG_CONFIG_HOME", Path.home() / ".config")) /
              "tether/devlink-device").read_text().strip()
    if not serial:
        raise ValueError("missing device")
    for method in (wifi, usb):
        try:
            await session(serial, method)
        except Exception as exc:
            # Library exception messages can contain identifiers or clipboard data.
            print(f"{method.__name__} unavailable ({type(exc).__name__})", flush=True)
    return 1


if __name__ == "__main__":
    logging.disable(logging.CRITICAL)
    raise SystemExit(asyncio.run(main()))
