"""Run with PYTHONPATH=scripts/devlink in the pymobiledevice3 environment."""
import asyncio
import base64
import io
import json
import unittest
from unittest.mock import AsyncMock, Mock

from PIL import Image
from bridge import Bridge, change, desktop_copy, selection
from pymobiledevice3.remote.core_device.pasteboard_service import data_item, text_item


def snapshot(n, *items):
    return {"pasteboard": {"metadata": {"nonce": "boot", "changeCount": n}, "items": list(items)}}


class Devlink(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        self.device = AsyncMock()
        self.writer = Mock(drain=AsyncMock())
        self.bridge = Bridge(self.device, None, self.writer)
        self.bridge.seen = change(snapshot(1))

    async def test_startup_keeps_existing_selections(self):
        self.device.get.return_value = snapshot(1)
        await self.bridge.sync()
        self.writer.write.assert_not_called()
        self.device.set.assert_not_called()

    async def test_notification_of_own_write_does_not_echo(self):
        self.bridge.pending = "linux"
        self.device.set.return_value = snapshot(2)
        self.device.get.return_value = snapshot(2)
        await self.bridge.sync()
        await self.bridge.sync()
        self.writer.write.assert_not_called()
        self.device.set.assert_awaited_once()

    async def test_repeat_copy_after_other_copy(self):
        self.device.get.side_effect = [snapshot(2), snapshot(2, text_item("hello")),
                                       snapshot(3), snapshot(3, text_item("hello"))]
        await self.bridge.sync()
        await self.bridge.sync()
        self.assertEqual(self.writer.write.call_count, 2)

    async def test_desktop_changes_during_device_read(self):
        async def read(**kwargs):
            self.bridge.revision = 2
            return snapshot(2, text_item("old"))
        self.device.get.side_effect = read
        await self.bridge.sync()
        self.writer.write.assert_not_called()

    async def test_image_chunks(self):
        data = b"x" * 600000
        await self.bridge.send_desktop(data, 8)
        packets = [json.loads(call.args[0]) for call in self.writer.write.call_args_list]
        self.assertEqual([p["action"] for p in packets], ["start", "chunk", "chunk", "finish"])
        self.assertEqual(packets[-1]["revision"], 8)
        self.assertEqual(b"".join(base64.b64decode(p["data"]) for p in packets[1:3]), data)

    async def test_incomplete_image(self):
        reader = asyncio.StreamReader()
        reader.feed_data(b'{"command":"file_end","transfer_id":"test"}\n')
        with self.assertRaises(ValueError):
            await desktop_copy(reader, {"command": "file_start", "size": 100, "transfer_id": "test"})

    def test_concealed_and_unsupported(self):
        item = text_item("hidden")
        item["types"].append("org.nspasteboard.ConcealedType")
        self.assertIsNone(selection(snapshot(1, item)))
        self.assertIsNone(selection(snapshot(1, data_item("public.jpeg", b"broken"))))

    def test_jpeg_to_png(self):
        data = io.BytesIO()
        Image.new("RGB", (6, 8)).save(data, "JPEG")
        png = selection(snapshot(1, data_item("public.jpeg", data.getvalue())))
        self.assertEqual(Image.open(io.BytesIO(png)).size, (6, 8))


if __name__ == "__main__":
    unittest.main()
