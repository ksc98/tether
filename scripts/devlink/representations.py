"""Turn iOS data representations into a single Linux clipboard offer."""
import asyncio
import io
import plistlib
import re
import subprocess
from html.parser import HTMLParser

from PIL import Image, ImageOps
from pymobiledevice3.remote.core_device.pasteboard_service import POLICY_ALL_PROMISED, PasteboardContent

try:
    from pillow_heif import register_heif_opener
except ImportError:
    pass
else:
    register_heif_opener()

try:
    from striprtf.striprtf import rtf_to_text
except ImportError:
    rtf_to_text = None

MAX_SELECTION = 128 * 1024 * 1024
MAX_IMAGE = 32 * 1024 * 1024
PLAIN = "text/plain"
PNG = "image/png"

# Only use image decoders with a signature check. In particular, never run
# the PostScript interpreter on arbitrary clipboard data.
Image.init()
RASTER_FORMATS = tuple(name for name, (_, probe) in Image.OPEN.items()
                       if probe and Image.MIME.get(name, "").startswith("image/"))


def concealed(items):
    return any("org.nspasteboard.ConcealedType" in item["types"] for item in items)


def attributed_text(raw):
    # Read the string field only. Never instantiate classes named by the archive.
    try:
        archive = plistlib.loads(raw, fmt=plistlib.FMT_BINARY)
        objects = archive["$objects"]
        root = objects[archive["$top"]["root"].data]
        string = root["NSString"]
        if isinstance(string, plistlib.UID):
            string = objects[string.data]
        return string if isinstance(string, str) else None
    except (ValueError, TypeError, OverflowError, KeyError, IndexError, AttributeError,
            RecursionError, plistlib.InvalidFileException):
        return None


def raster(raw):
    """Recognize the encoded bytes regardless of the name the source app chose."""
    if raw.startswith(b"\x89PNG\r\n\x1a\n"):
        return PNG, raw
    try:
        with Image.open(io.BytesIO(raw), formats=RASTER_FORMATS) as im:
            mime = im.get_format_mimetype()
            if im.width * im.height > 40_000_000:
                return mime, None
            buf = io.BytesIO()
            ImageOps.exif_transpose(im).convert("RGBA").save(buf, "PNG", compress_level=1)
            return mime, buf.getvalue() if buf.tell() <= MAX_IMAGE else None
    except Exception:  # A failing codec must not suppress the original representation.
        return None, None


class TextOnly(HTMLParser):
    def __init__(self):
        super().__init__()
        self.parts = []
        self.hidden = False

    def handle_starttag(self, tag, attrs):
        if tag in ("style", "script"):
            self.hidden = True
        elif tag in ("br", "p", "div", "li"):
            self.parts.append("\n")

    def handle_endtag(self, tag):
        if tag in ("style", "script"):
            self.hidden = False

    def handle_data(self, data):
        if not self.hidden:
            self.parts.append(data)


def identify(raw):
    # Use the host MIME database for documents and app-specific types.
    try:
        result = subprocess.run(["file", "--brief", "--mime-type", "-"], input=raw[:65536],
                                capture_output=True, timeout=2)
        mime = result.stdout.strip().decode("ascii")
        if re.fullmatch(r"[a-z0-9.+_-]+/[a-z0-9.+_-]+", mime):
            return mime
    except (OSError, subprocess.TimeoutExpired, UnicodeError):
        pass
    return "application/octet-stream"


def readable(raw, mime):
    try:
        if raw.startswith(b"bplist00"):
            return attributed_text(raw)
        if raw.startswith(b"{\\rtf"):
            return rtf_to_text(raw.decode("latin1")) if rtf_to_text else None
        if raw.startswith((b"\xff\xfe", b"\xfe\xff")):
            return raw.decode("utf-16")
        if not mime.startswith("text/") or b"\0" in raw:
            return None
        text = raw.decode("utf-8-sig")
        if mime == "text/html":
            parser = TextOnly()
            parser.feed(text)
            parser.close()
            return "".join(parser.parts).strip()
        return text
    except Exception:  # Malformed rich text can still be offered as-is.
        return None


def collect(snapshot):
    items = snapshot["pasteboard"]["items"]
    needs_more = False
    plain = []
    originals = {}
    png = None
    for index, item in enumerate(items):
        values = item["data"]
        content = PasteboardContent.from_snapshot({"items": [item]})
        text = content.text
        item_png = None
        if content.image and content.image not in [v.get("data") for v in values.values()]:
            _, item_png = raster(content.image)
        for uti, entry in values.items():
            raw = entry.get("data")
            if isinstance(raw, str):
                raw = raw.encode()
            if not raw or not isinstance(raw, bytes):
                continue
            if text and raw == text.encode():
                continue
            if raw == item_png:
                continue
            mime, converted = raster(raw)
            if converted and not item_png:
                item_png = converted
            if not mime:
                mime = identify(raw)
                if uti == "public.html":
                    mime = "text/html"
                text = text or readable(raw, mime)
            if mime == PLAIN and text and raw == text.encode():
                continue
            if mime == PNG and raw == item_png and not png:
                continue
            if mime in (PLAIN, PNG) or mime in originals or raw.startswith(b"bplist00"):
                # A private representation still belongs to the selection, even
                # when the Linux MIME database has no corresponding format.
                tag = re.sub("[^a-z0-9.+_-]", "-", uti.lower())[:150]
                mime = f"application/x-apple-{index}-{tag}"
                if mime in originals:
                    mime += f"-{len(originals)}"
            originals[mime] = raw
        if not text and not item_png and any(not values.get(t, {}).get("data") for t in item["types"]):
            needs_more = True
        png = png or item_png
        if text and (not item_png or text.strip("\ufffc \t\r\n")):
            plain.append(text)
    result = {}
    if plain:
        result[PLAIN] = "\n".join(plain).encode()
    if png:
        result[PNG] = png
    result.update(originals)
    # Reserve slots for the desktop aliases of text/plain.
    remaining = MAX_SELECTION
    bounded = {}
    for mime, data in result.items():
        if len(data) > remaining or len(bounded) >= 120:
            print("Clipboard representation exceeds transfer limits", flush=True)
            continue
        bounded[mime] = data
        remaining -= len(data)
    return bounded, needs_more


def formats(snapshot):
    if concealed(snapshot["pasteboard"]["items"]):
        return {}
    return collect(snapshot)[0]


async def read_formats(device, snapshot):
    # Some apps provide only a private primary object. Resolve their alternatives
    # only when needed. Eager full reads can stall the iOS Notes provider.
    items = snapshot["pasteboard"]["items"]
    if concealed(items):
        return snapshot, {}
    offer, missing = await asyncio.to_thread(collect, snapshot)
    if missing:
        full = await device.get()
        current = await device.get(data_policy=POLICY_ALL_PROMISED)
        if current["pasteboard"]["metadata"] != full["pasteboard"]["metadata"]:
            # A newer copy arrived while the app was rendering its promised data.
            return snapshot, {}
        resolved = await asyncio.to_thread(formats, full)
        if full["pasteboard"]["metadata"] == snapshot["pasteboard"]["metadata"] and not concealed(full["pasteboard"]["items"]):
            resolved = resolved or offer
        return full, resolved
    return snapshot, offer
