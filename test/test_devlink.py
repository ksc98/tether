"""Run with PYTHONPATH=scripts/devlink in the pymobiledevice3 environment."""
import asyncio
import base64
import io
import json
import plistlib
import unittest
from unittest.mock import AsyncMock, Mock

from PIL import Image
from bridge import Bridge, change, desktop_copy
from representations import formats, read_formats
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
        actions = [json.loads(c.args[0])["action"] for c in self.writer.write.call_args_list]
        self.assertEqual(actions.count("commit"), 2)

    async def test_desktop_changes_during_device_read(self):
        async def read(**kwargs):
            self.bridge.revision = 2
            return snapshot(2, text_item("old"))
        self.device.get.side_effect = read
        await self.bridge.sync()
        self.writer.write.assert_not_called()

    async def test_image_chunks(self):
        data = b"x" * 600000
        await self.bridge.send_desktop({"image/png": data}, 8)
        packets = [json.loads(call.args[0]) for call in self.writer.write.call_args_list]
        self.assertEqual([p["action"] for p in packets], ["begin", "format", "chunk", "chunk", "commit"])
        self.assertEqual(packets[-1]["revision"], 8)
        self.assertEqual(b"".join(base64.b64decode(p["data"]) for p in packets[2:4]), data)

    async def test_incomplete_image(self):
        reader = asyncio.StreamReader()
        reader.feed_data(b'{"command":"file_end","transfer_id":"test"}\n')
        with self.assertRaises(ValueError):
            await desktop_copy(reader, {"command": "file_start", "size": 100, "transfer_id": "test"})

    def test_concealed_and_unsupported(self):
        item = text_item("hidden")
        item["types"].append("org.nspasteboard.ConcealedType")
        self.assertEqual(formats(snapshot(1, item)), {})
        self.assertNotIn("image/png", formats(snapshot(1, data_item("public.jpeg", b"broken"))))

    def test_jpeg_to_png(self):
        data = io.BytesIO()
        Image.new("RGB", (6, 8)).save(data, "JPEG")
        offer = formats(snapshot(1, data_item("public.jpeg", data.getvalue())))
        self.assertEqual(offer["image/jpeg"], data.getvalue())
        png = offer["image/png"]
        self.assertEqual(Image.open(io.BytesIO(png)).size, (6, 8))


    async def test_private_image_and_screenshot_copy_delete(self):
        data = io.BytesIO()
        Image.new("RGB", (6, 8)).save(data, "PNG")
        for uti in ("com.apple.uikit.image", "unknown.private"):
            item = data_item(uti, data.getvalue())
            item["types"].append("public.png")
            item["data"]["public.png"] = {}
            _, offer = await read_formats(self.device, snapshot(1, item))
            self.assertEqual(offer["image/png"], data.getvalue())
        self.device.get.assert_not_awaited()

    def test_attributed_string(self):
        raw = plistlib.dumps({"$objects": ["$null", {"NSString": plistlib.UID(2)}, "λ"],
                              "$top": {"root": plistlib.UID(1)}}, fmt=plistlib.FMT_BINARY)
        offer = formats(snapshot(1, data_item("com.apple.uikit.attributedstring", raw)))
        self.assertEqual(offer["text/plain"], "λ".encode())
        self.assertIn(raw, offer.values())

    async def test_promised_and_stale(self):
        item = data_item("unknown.private", b"\x00\xff" * 40)
        item["types"].append("public.utf8-plain-text")
        primary = snapshot(2, item)
        full = snapshot(2, text_item("secondary"))
        self.device.get.side_effect = [full, snapshot(2), full, snapshot(3)]
        self.assertEqual((await read_formats(self.device, primary))[1]["text/plain"], b"secondary")
        self.assertEqual((await read_formats(self.device, primary))[1], {})

    def test_document_and_unknown_binary(self):
        for raw in (b"%PDF-1.7\n", b"\x00\xff" * 40):
            self.assertIn(raw, formats(snapshot(1, data_item("unknown.private", raw))).values())

    def test_rich_text_and_multiple_items(self):
        items = [data_item("public.html", b"<b>one</b>"), data_item("private", "two".encode("utf-16")),
                 text_item("three")]
        offer = formats(snapshot(1, *items))
        self.assertEqual(offer["text/plain"], b"one\ntwo\nthree")
        self.assertEqual(offer["text/html"], b"<b>one</b>")


if __name__ == "__main__":
    unittest.main()
