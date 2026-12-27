"""Team pictures the owner has added, kept in logos/ as ABBR.png."""
import io
import re
from pathlib import Path

from PIL import Image

FOLDER = Path(__file__).resolve().parent / "logos"
MAX_BYTES, MAX_SIDE = 400_000, 4000
_cache = {}


def _path(abbr):
    if not re.fullmatch(r"[A-Z]{2,3}", abbr or ""):
        raise ValueError("Use a team abbreviation like IND")
    return FOLDER / f"{abbr}.png"


def _open(src):
    im = Image.open(src, formats=["PNG"])
    if max(im.size) > MAX_SIDE:
        raise ValueError("That image is too large")
    im = im.convert("RGBA")
    box = im.getchannel("A").point(lambda a: 255 if a > 40 else 0).getbbox()
    if not box:
        raise ValueError("That image is blank")
    im = im.crop(box)                         # trim see-through edges
    im.thumbnail((128, 128), Image.LANCZOS)
    return im


def save(abbr, data):
    path = _path(abbr)
    try:
        im = _open(io.BytesIO(data))
    except (OSError, SyntaxError, Image.DecompressionBombError):
        raise ValueError("That file isn't an image I can read") from None
    FOLDER.mkdir(exist_ok=True)
    tmp = path.with_suffix(".tmp")
    im.save(tmp, "PNG")
    tmp.replace(path)


def remove(abbr):
    _path(abbr).unlink(missing_ok=True)


def names():
    return sorted(p.stem for p in FOLDER.glob("*.png") if re.fullmatch(r"[A-Z]{2,3}", p.stem))


def get(abbr, side):
    """The logo fitted inside a side x side box, or None."""
    try:
        path = _path(abbr)
        stamp = path.stat().st_mtime_ns
    except (ValueError, OSError):
        return None
    key = (abbr, side)
    if _cache.get(key, (0,))[0] != stamp:
        try:
            im = _open(path)
            k = side / max(im.size)
            im = im.resize([max(1, round(v * k)) for v in im.size], Image.LANCZOS)
        except Exception as e:
            print(f"can't use logos/{abbr}.png:", e, flush=True)
            im = None
        _cache[key] = (stamp, im)
    return _cache[key][1]


def backing(im, main):
    """A background the logo stays visible on: the team color if it works, else white or black."""
    px = [p for p in im.get_flattened_data() if p[3] > 128] if hasattr(im, "get_flattened_data") \
        else [p for p in im.getdata() if p[3] > 128]

    def lost(bg):
        return sum(sum(abs(p[i] - bg[i]) for i in range(3)) < 130 for p in px) / max(1, len(px))
    if lost(main) < .2:
        return main
    return min(((255, 255, 255), (0, 0, 0)), key=lost)
