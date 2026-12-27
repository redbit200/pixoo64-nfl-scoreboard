"""Minimal client for the Pixoo 64's local HTTP API."""
import base64
import json
import socket
import struct
import time
import urllib.request

from PIL import GifImagePlugin, Image

FIND_URL = "https://app.divoom-gz.com/Device/ReturnSameLANDevice"


def _post(url, body, timeout):
    req = urllib.request.Request(url, json.dumps(body).encode(), {"Content-Type": "application/json"})
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return json.loads(r.read().decode("utf-8", "replace") or "{}")


def find():
    """Ask Divoom's lookup service which of its devices share this network."""
    devices = _post(FIND_URL, {}, 10).get("DeviceList") or []
    for d in devices:
        if is_pixoo64(d) and d.get("DevicePrivateIP"):
            return d["DevicePrivateIP"]
    if devices:
        seen = ", ".join(f"{d.get('DeviceName', '?')} at {d.get('DevicePrivateIP', '?')}" for d in devices)
        raise OSError(f"found {seen}, but couldn't tell if that's a Pixoo 64. "
                      "If it is, enter its IP address below")
    return ""


def is_pixoo64(device):
    """Never guess: other Divoom devices on the network must be left alone."""
    name = str(device.get("DeviceName", "")).lower().replace(" ", "").replace("-", "")
    if "pixoo64" in name:
        return True
    try:
        return 90 <= int(device.get("Hardware")) <= 99     # the Pixoo 64's hardware numbers
    except (TypeError, ValueError):
        return False


def make_gif(frames, ms=100):
    """A looping GIF of complete frames.

    Pillow's own multi-frame writer stores only the parts that changed, which the
    Pixoo is reported to draw badly, so each full frame is written out here.
    """
    w, h = frames[0].size
    out = [b"GIF89a", struct.pack("<HHBBB", w, h, 0, 0, 0),
           b"\x21\xff\x0bNETSCAPE2.0\x03\x01\x00\x00\x00"]
    for im in frames:
        p = im.convert("RGB").quantize(256, method=Image.Quantize.MEDIANCUT, dither=Image.Dither.NONE)
        pal = bytes(p.getpalette()[:768]).ljust(768, b"\0")
        chunks = GifImagePlugin.getdata(p)
        body = b"".join(chunks)
        # keep only the compressed pixels; write our own frame header and color table
        pixels = body[body.index(b"\x2c") + 10:]
        out += [b"\x21\xf9\x04" + struct.pack("<BHBB", 2 << 2, ms // 10, 0, 0),
                b"\x2c" + struct.pack("<HHHHB", 0, 0, w, h, 0x87), pal, pixels]
    out.append(b"\x3b")
    return b"".join(out)


class Pixoo:
    RESET_EVERY = 30        # the display can lock up near 300 pushes without this

    def __init__(self, ip):
        self.ip, self.count, self.pic_id, self.last = ip, None, 0, 0.0

    def cmd(self, command, **args):
        res = _post(f"http://{self.ip}/post", {"Command": command, **args}, 8)
        if res.get("error_code", 0) != 0:
            raise OSError(f"Pixoo refused {command}: {res}")
        return res

    def show(self, frames, ms=100):
        wait = 1.0 - (time.monotonic() - self.last)
        if wait > 0:
            time.sleep(wait)
        if self.count is None or self.count >= self.RESET_EVERY:
            self.cmd("Draw/ResetHttpGifId")
            self.count = self.pic_id = 0
        self.pic_id += 1
        self.count += 1
        try:
            for i, im in enumerate(frames):
                self.cmd("Draw/SendHttpGif", PicNum=len(frames), PicWidth=64, PicOffset=i,
                         PicID=self.pic_id, PicSpeed=ms,
                         PicData=base64.b64encode(im.convert("RGB").tobytes()).decode())
        except Exception:
            self.count = None                 # start clean next time
            raise
        finally:
            self.last = time.monotonic()

    def play_url(self, url):
        """Have the Pixoo download and loop a GIF; this skips its Loading screen."""
        if len(url.encode()) > 255:           # longer addresses reboot the display
            raise ValueError("animation address is too long")
        self.cmd("Device/PlayTFGif", FileType=2, FileName=url)

    def my_address(self):
        """This computer's address as the Pixoo sees it."""
        with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as s:
            s.connect((self.ip.split(":")[0], 80))
            return s.getsockname()[0]

    def channel(self):
        return self.cmd("Channel/GetIndex").get("SelectIndex", 0)

    def set_channel(self, index):
        self.cmd("Channel/SetIndex", SelectIndex=index)

    def brightness(self, value):
        self.cmd("Channel/SetBrightness", Brightness=value)
