"""Everything that turns a game into 64x64 pictures."""
import math
import random

from PIL import Image, ImageDraw

import logos
from scores import to_goal

SIZE = 64
WHITE, BLACK = (255, 255, 255), (0, 0, 0)
GREY, YELLOW, BRIGHT_RED, GREEN = (120, 120, 120), (255, 210, 0), (255, 40, 30), (0, 90, 25)
FRAME_MS = 100

# 3x5 pixel font: five rows per character, each row is 3 bits
_F = {
    "A": "25755", "B": "65656", "C": "34443", "D": "65556", "E": "74647", "F": "74644",
    "G": "34553", "H": "55755", "I": "72227", "J": "11152", "K": "55655", "L": "44447",
    "M": "57755", "N": "65555", "O": "75557", "P": "65644", "Q": "25563", "R": "65655",
    "S": "34216", "T": "72222", "U": "55557", "V": "55552", "W": "55775", "X": "55255",
    "Y": "55222", "Z": "71247", "0": "75557", "1": "26227", "2": "71747", "3": "71717",
    "4": "55711", "5": "74717", "6": "74757", "7": "71122", "8": "75757", "9": "75717",
    "&": "25356", "-": "00700", "+": "02720", "'": "22000", "/": "11244", "@": "25543",
    "?": "71202",
}
_NARROW = {":": [0, 1, 0, 1, 0], ".": [0, 0, 0, 0, 1], "!": [1, 1, 1, 0, 1], " ": [0] * 5}
# letters that turn to mush at three pixels wide
_WIDE = {"M": (5, [17, 27, 21, 17, 17]), "W": (5, [17, 17, 21, 27, 17]),
         "N": (4, [9, 13, 11, 9, 9]), "&": (5, [12, 18, 13, 18, 13])}


def _glyph(ch):
    if ch in _NARROW:
        return 1, _NARROW[ch]
    if ch in _WIDE:
        return _WIDE[ch]
    return 3, [int(c) for c in _F.get(ch, _F["?"])]


def text_width(s, scale=1):
    return sum((_glyph(c)[0] + 1) * scale for c in s.upper()) - scale if s else 0


def text(d, x, y, s, color=WHITE, scale=1):
    for ch in s.upper():
        w, rows = _glyph(ch)
        for ry, bits in enumerate(rows):
            for rx in range(w):
                if bits >> (w - 1 - rx) & 1:
                    px, py = x + rx * scale, y + ry * scale
                    d.rectangle([px, py, px + scale - 1, py + scale - 1], fill=color)
        x += (w + 1) * scale


def ctext(d, y, s, color=WHITE, scale=1):
    while scale > 1 and text_width(s, scale) > SIZE:
        scale -= 1
    text(d, (SIZE - text_width(s, scale)) // 2, y, s, color, scale)


def rgb(h, default=(60, 60, 60)):
    try:
        return tuple(int(h[i:i + 2], 16) for i in (0, 2, 4))
    except (TypeError, ValueError):
        return default


def lum(c):
    return .299 * c[0] + .587 * c[1] + .114 * c[2]


def ink(bg):
    return BLACK if lum(bg) > 150 else WHITE


def palette(team):
    """(main, accent) for a team, always two visibly different, visible colors."""
    a, b = rgb(team["color"]), rgb(team["alt"], WHITE)
    if lum(b) < 45:
        b = WHITE if lum(a) < 200 else (90, 90, 90)
    if abs(lum(a) - lum(b)) < 25:
        b = WHITE if lum(a) < 150 else (40, 40, 40)
    return a, b


def new():
    im = Image.new("RGB", (SIZE, SIZE))
    return im, ImageDraw.Draw(im)


def _ball_icon(d, x, y):
    d.rectangle([x + 1, y, x + 4, y + 4], fill=(150, 75, 20))
    d.rectangle([x, y + 1, x + 5, y + 3], fill=(150, 75, 20))
    d.line([x + 2, y + 2, x + 3, y + 2], fill=WHITE)


def _paste_logo(im, logo, cx, cy):
    im.paste(logo, (cx - logo.width // 2, cy - logo.height // 2), logo)


def _team_row(im, d, y, team, has_ball, timeouts, dim):
    main, accent = palette(team)
    if dim:
        main = tuple(c // 3 for c in main)
    fg = GREY if dim else ink(main)
    d.rectangle([0, y, 63, y + 18], fill=main)
    d.rectangle([0, y, 1, y + 18], fill=accent)
    logo = logos.get(team["abbr"], 17)
    left, bars, tab = 4, y + 15, (33, y + 6)
    if logo:
        bg = logos.backing(logo, palette(team)[0])
        if bg != palette(team)[0]:
            d.rectangle([2, y, 20, y + 18], fill=bg)
        if dim:
            logo = logo.copy()
            logo.putalpha(logo.getchannel("A").point(lambda v: v // 2))
        _paste_logo(im, logo, 11, y + 9)
        left, bars, tab = 23, y + 15, (23, y + 7)
        text(d, left, y + 1, team["abbr"][:3], fg)
    else:
        text(d, left, y + 3, team["abbr"][:3], fg, 2)
    if timeouts is not None:
        w = 5 if logo else 6
        for i in range(3):
            if i < timeouts:
                d.rectangle([left + i * w, bars, left + i * w + w - 3, bars + 1], fill=fg)
    if has_ball:
        # sits on a dark tab so it reads on brown and orange teams too
        d.rectangle([tab[0], tab[1], tab[0] + 7, tab[1] + 6], fill=BLACK)
        _ball_icon(d, tab[0] + 1, tab[1] + 1)
    s = str(team["score"])
    scale = 3 if len(s) < 3 else 2
    text(d, 62 - text_width(s, scale), y + (2 if scale == 3 else 4), s, fg, scale)


def _field(d, g):
    """Field strip: away end zone on the left, home end zone on the right."""
    d.rectangle([0, 60, 63, 63], fill=GREEN)
    d.rectangle([0, 60, 1, 63], fill=palette(g["away"])[0])
    d.rectangle([62, 60, 63, 63], fill=palette(g["home"])[0])
    d.line([32, 60, 32, 63], fill=(0, 140, 45))
    if g["yard"] is None:
        return
    x = lambda yd: 2 + round(max(0, min(100, yd)) * 59 / 100)
    way = 1 if g["ball"] == g["away"]["id"] else -1
    if g["distance"] and g["ball"]:
        t = x(g["yard"] + way * g["distance"])
        d.line([t, 60, t, 63], fill=YELLOW)
    b = x(g["yard"])
    d.rectangle([b - 1, 60, b, 63], fill=WHITE)


def period_name(p):
    return f"Q{p}" if p <= 4 else "OT" if p == 5 else f"{p - 4}OT"


def scoreboard(g, kickoff=""):
    im, d = new()
    live, final = g["state"] == "in", g["state"] == "post"
    a, h = g["away"], g["home"]
    for y, me, them in ((0, a, h), (20, h, a)):
        _team_row(im, d, y, me, live and g["ball"] == me["id"], me["timeouts"] if live else None,
                  final and me["score"] < them["score"])
    if g["state"] == "pre":
        day, _, tm = kickoff.partition("|")
        ctext(d, 43, day, YELLOW)
        ctext(d, 51, tm, WHITE, 2)
    elif final:
        ctext(d, 43, "FINAL", YELLOW, 2)
        ctext(d, 57, "OVERTIME" if g["period"] > 4 else "", GREY)
    elif g["halftime"]:
        ctext(d, 46, "HALF", YELLOW, 2)
    else:
        text(d, 1, 41, period_name(g["period"]), YELLOW, 2)
        text(d, 63 - text_width(g["clock"], 2), 41, g["clock"], WHITE, 2)
        if g["down"]:
            ctext(d, 53, g["down"], BRIGHT_RED if g["redzone"] else WHITE)
        _field(d, g)
    return im


# ------------------------------------------------------------------ Red Zone

RED = (200, 20, 20)


def _short_down(g):
    return g["down"].upper().replace("GOAL", "G")


def _red_bar(d, more):
    d.rectangle([0, 0, 63, 6], fill=RED)
    text(d, 2, 1, "RED ZONE")
    for i in range(min(more, 5)):             # one dot per game you can't see
        d.rectangle([60 - i * 4, 2, 61 - i * 4, 4], fill=YELLOW)


def _last_twenty(d, y, h, g):
    """The final 20 yards, always driving to the right."""
    d.rectangle([0, y, 63, y + h], fill=GREEN)
    defense = g["home"] if g["ball"] == g["away"]["id"] else g["away"]
    main, accent = palette(defense)
    hidden = lum(main) < 40 or sum(abs(a - b) for a, b in zip(main, GREEN)) < 110
    d.rectangle([54, y, 63, y + h], fill=accent if hidden else main)
    x = lambda yards: round(53 - max(0, min(20, yards)) * 2.55)
    for yards in (5, 10, 15, 20):
        d.line([x(yards), y, x(yards), y + h], fill=(0, 140, 45))
    n = to_goal(g)
    if n is None or n > 20:
        return
    if 0 < g["distance"] < n:
        d.line([x(n - g["distance"]), y, x(n - g["distance"]), y + h], fill=YELLOW)
    _ball_icon(d, max(0, x(n) - 3), y + h // 2 - 2)


def _red_row(im, d, y, team, has_ball):
    main, accent = palette(team)
    fg = ink(main)
    d.rectangle([0, y, 63, y + 14], fill=main)
    d.rectangle([0, y, 1, y + 14], fill=accent)
    logo = logos.get(team["abbr"], 13)
    if logo:
        bg = logos.backing(logo, main)
        if bg != main:
            d.rectangle([2, y, 16, y + 14], fill=bg)
        _paste_logo(im, logo, 9, y + 7)
        text(d, 19, y + 5, team["abbr"], fg)
    else:
        text(d, 4, y + 3, team["abbr"], fg, 2)
    if has_ball:
        d.rectangle([34, y + 4, 41, y + 10], fill=BLACK)
        _ball_icon(d, 35, y + 5)
    s = str(team["score"])
    text(d, 62 - text_width(s, 2), y + 3, s, fg, 2)


def red_single(g, more=0):
    im, d = new()
    _red_bar(d, more)
    for y, t in ((7, g["away"]), (23, g["home"])):
        _red_row(im, d, y, t, g["ball"] == t["id"])
    text(d, 1, 40, f"{period_name(g['period'])} {g['clock']}", YELLOW)
    s = _short_down(g)
    text(d, 63 - text_width(s), 40, s)
    _last_twenty(d, 47, 16, g)
    return im


def red_split(a, b, more=0):
    im, d = new()
    _red_bar(d, more)
    for y, g in ((7, a), (36, b)):
        for x, t in ((0, g["away"]), (32, g["home"])):
            main = palette(t)[0]
            d.rectangle([x, y, x + 31, y + 8], fill=main)
            text(d, x + 2, y + 2, t["abbr"], ink(main))
            s = str(t["score"])
            text(d, x + 30 - text_width(s), y + 2, s, ink(main))
            if g["ball"] == t["id"]:
                d.rectangle([x, y + 9, x + 31, y + 9], fill=YELLOW)
        left = "HALFTIME" if g["halftime"] else "FINAL" if g["state"] == "post" \
            else f"{period_name(g['period'])} {g['clock']}"
        text(d, 1, y + 12, left, YELLOW)
        s = _short_down(g)
        text(d, 63 - text_width(s), y + 12, s)
        _last_twenty(d, y + 18, 8, g)
    d.line([0, 35, 63, 35], fill=RED)
    return im


PER_PAGE = 8


def board(games, times=None, tall=False):
    """Up to eight games at once; tall gives four or fewer a second line each."""
    im, d = new()
    step = 16 if tall else 8
    top = (SIZE - step * len(games)) // 2
    soft, grey = (200, 200, 200), (130, 130, 130)
    for i, g in enumerate(games):
        y = top + i * step + 1 + (1 if tall else 0)
        a, h, pre = g["away"], g["home"], g["state"] == "pre"
        for x, end, me, them in ((1, 23, a, h), (28, 50, h, a)):
            ahead = not pre and me["score"] > them["score"]
            text(d, x, y, me["abbr"], WHITE if ahead else soft)
            if not pre:
                s = str(me["score"])
                text(d, end - text_width(s), y, s, YELLOW if ahead else soft)
        when = (times or {}).get(g["id"], "") if pre else "HT" if g["halftime"] else period_name(g["period"])
        text(d, 63 - text_width(when), y, when, grey)
        if tall and not pre and not g["halftime"]:
            text(d, 1, y + 7, g["clock"], grey)
            s = _short_down(g)
            text(d, 50 - text_width(s), y + 7, s, grey)
        if tall and i:
            d.line([0, y - 3, 63, y - 3], fill=(40, 40, 40))
    return im


# ---------------------------------------------------------------- animations

def _confetti(d, i, n, colors, seed=1):
    r = random.Random(seed)
    for _ in range(45):
        x, y0, sp, c = r.randrange(64), r.randrange(64), r.choice((1, 2)), r.choice(colors)
        # whole laps per loop, so the animation repeats without a jump
        y = (y0 + i * 64 * sp / n) % 64
        d.rectangle([x, y, x + 1, y + 1], fill=c)


def _football(d, cx, cy, ln, angle):
    ca, sa = math.cos(angle), math.sin(angle)
    top, bot = [], []
    for k in range(-8, 9):
        t = k / 8
        px, w = t * ln, (1 - t * t) * ln * .58
        top.append((cx + px * ca - w * sa, cy + px * sa + w * ca))
        bot.append((cx + px * ca + w * sa, cy + px * sa - w * ca))
    d.polygon(top + bot[::-1], fill=(160, 80, 25))
    if ln > 5:
        d.line([cx - ln * .4 * ca, cy - ln * .4 * sa, cx + ln * .4 * ca, cy + ln * .4 * sa], fill=WHITE)
        for t in (-.25, 0, .25):
            x, y = cx + t * ln * ca, cy + t * ln * sa
            d.line([x - 2 * -sa, y - 2 * ca, x + 2 * -sa, y + 2 * ca], fill=WHITE)


def _word(d, y, s, color, scale):
    ctext(d, y + 1, s, BLACK, scale)
    ctext(d, y, s, color, scale)


def touchdown(team, g):
    main, accent = palette(team)
    out = []
    for i in range(8):                       # the throw
        im, d = new()
        for yy in range(4, 64, 12):
            d.line([0, yy, 63, yy], fill=(0, 45, 12))
        x, y = -10 + i * 11, 44 - math.sin(i / 7 * math.pi) * 24
        for k in range(1, 5):
            d.line([x - 8 - k * 6, y + k * 2 - 4, x - 4 - k * 6, y + k * 2 - 4], fill=accent)
        _football(d, x, y, 13, math.cos(i / 7 * math.pi) * -.5)
        out.append(im)
    big = logos.get(team["abbr"], 46)
    if big:                                  # the logo drops in
        bg = logos.backing(big, main)
        for k in (.35, .7, 1.1, 1, 1, 1):
            im, d = new()
            d.rectangle([0, 0, 63, 63], fill=bg)
            sized = big.resize([max(1, round(v * k)) for v in big.size], Image.LANCZOS)
            _paste_logo(im, sized, 32, 32)
            out.append(im)
    party = 10 if big else 16
    for i in range(party):                   # the party
        im, d = new()
        flip = i % 4 < 2
        d.rectangle([0, 0, 63, 63], fill=main)
        _confetti(d, i, party, [accent, WHITE, YELLOW])
        d.rectangle([0, 13, 63, 50], fill=tuple(c // 2 for c in main))
        d.rectangle([0, 13, 63, 13], fill=accent)
        d.rectangle([0, 50, 63, 50], fill=accent)
        _word(d, 16, "TOUCH", YELLOW if flip else WHITE, 3)
        _word(d, 33, "DOWN", WHITE if flip else YELLOW, 3)
        out.append(im)
    return out


def field_goal(team, g):
    main, accent = palette(team)
    out = []
    for i in range(20):
        im, d = new()
        good = i >= 11
        d.rectangle([0, 0, 63, 63], fill=main if good and i % 4 < 2 else (0, 0, 14))
        d.rectangle([0, 54, 63, 63], fill=GREEN)
        d.rectangle([31, 38, 32, 54], fill=YELLOW)
        d.rectangle([16, 37, 47, 38], fill=YELLOW)
        d.rectangle([16, 8, 17, 38], fill=YELLOW)
        d.rectangle([46, 8, 47, 38], fill=YELLOW)
        if not good:
            t = i / 10
            _football(d, 22 + 10 * t, 60 - 42 * math.sin(t * math.pi * .62), 9 - 6 * t, i * 1.3)
        else:
            _word(d, 14, "+3", WHITE, 3)
            d.rectangle([0, 53, 63, 63], fill=BLACK)
            _word(d, 56, "IT'S GOOD!", accent if lum(accent) > 60 else WHITE, 1)
        out.append(im)
    return out


def big_word(lines, team, loops=16):
    """Flashing stripes with one or two words; used for turnovers and small scores."""
    main, accent = palette(team)
    out = []
    for i in range(loops):
        im, d = new()
        for x in range(-64, 128, 16):
            s = x + (i * 2) % 16
            d.polygon([(s, 63), (s + 8, 63), (s + 40, 0), (s + 32, 0)], fill=main)
        d.rectangle([0, 15, 63, 48], fill=BLACK)
        d.rectangle([0, 14, 63, 15], fill=accent)
        d.rectangle([0, 48, 63, 49], fill=accent)
        c = WHITE if i % 4 < 2 else YELLOW
        if len(lines) == 1:
            _word(d, 24, lines[0], c, 3)
        else:
            _word(d, 19, lines[0], c, 2)
            _word(d, 34, lines[1], WHITE, 2)
        out.append(im)
    return out


def win(team, g):
    main, accent = palette(team)
    r = random.Random(4)
    bursts = [(r.randrange(8, 56), r.randrange(6, 26), k * 4, r.choice([accent, YELLOW, WHITE, main]))
              for k in range(6)]
    out = []
    a, h = g["away"], g["home"]
    logo = logos.get(team["abbr"], 26)
    for i in range(24):
        im, d = new()
        for bx, by, start, c in bursts:
            age = (i - start) % 24
            if age < 9:
                fade = tuple(int(v * (1 - age / 10)) for v in c)
                for k in range(12):
                    an = k * math.pi / 6
                    x, y = bx + math.cos(an) * age * 2, by + math.sin(an) * age * 2 + age * age * .1
                    d.rectangle([x, y, x + 1, y + 1], fill=fade)
        if logo:
            bg = logos.backing(logo, BLACK)
            if bg != BLACK:
                d.rectangle([17, 0, 46, 28], fill=bg)
            _paste_logo(im, logo, 32, 14)
        d.rectangle([0, 29, 63, 63], fill=main)
        d.rectangle([0, 29, 63, 29], fill=accent)
        fg = ink(main)
        _word_plain = YELLOW if i % 6 < 3 and fg == WHITE else fg
        ctext(d, 32, team["abbr"] + " WIN", _word_plain, 2)
        hi, lo = max(a["score"], h["score"]), min(a["score"], h["score"])
        ctext(d, 47, f"{hi}-{lo}", fg, 2)
        out.append(im)
    return out


def celebration(kind, team, g):
    if kind == "td":
        return touchdown(team, g)
    if kind == "fg":
        return field_goal(team, g)
    if kind == "win":
        return win(team, g)
    words = {"pat": ["+1"], "two": ["2-PT", "GOOD!"], "safety": ["SAFETY", "+2"],
             "int": ["PICKED", "OFF!"], "fumble": ["FUMBLE", team["abbr"] + " BALL"]}
    return big_word(words[kind], team)
