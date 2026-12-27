#!/usr/bin/env python3
"""NFL scoreboard for the Divoom Pixoo 64. Run it, then open http://<this computer>:8064"""
import io
import json
import os
import re
import signal
import sys
import threading
import time
from collections import deque
from datetime import datetime
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

import draw
import logos
import pixoo
import scores

HERE = Path(__file__).resolve().parent
CONFIG = Path(os.environ.get("PIXOO_NFL_CONFIG", HERE / "config.json"))
PORT = int(os.environ.get("PIXOO_NFL_PORT", 8064))
DEFAULTS = {
    "pixoo_ip": "",            # blank = look it up
    "team": "IND",             # the team "Auto" follows
    "show": "auto",            # auto, off, or a game id
    "delay": 0,                # seconds to hold scores back to match your TV
    "brightness": None,        # None = leave the Pixoo's own setting alone
    "celebrate": "both",       # both, or mine (only your team's plays)
    "pregame_minutes": 30,
    "final_minutes": 15,
}
ANIMATION_SECONDS = {"td": 10, "fg": 8, "win": 25, "pat": 4}
KINDS = ("td", "fg", "int", "fumble", "safety", "two", "pat", "win")


def log(*a):
    print(datetime.now().strftime("%H:%M:%S"), *a, flush=True)


def clean(key, v):
    """Validate one setting; raises ValueError if it makes no sense."""
    if key == "pixoo_ip":
        v = str(v).strip()
        if v and not re.fullmatch(r"(\d{1,3}\.){3}\d{1,3}(:\d+)?", v):
            raise ValueError("That doesn't look like an IP address")
        return v
    if key == "team":
        v = str(v).strip().upper()
        if not re.fullmatch(r"[A-Z]{2,3}", v):
            raise ValueError("Use a team abbreviation like IND")
        return v
    if key == "show":
        v = str(v)
        if not re.fullmatch(r"auto|off|demo|\d+", v):
            raise ValueError("Unknown game")
        return v
    if key == "celebrate":
        if v not in ("both", "mine"):
            raise ValueError("Unknown option")
        return v
    if key == "brightness" and v is None:
        return None
    lo, hi = {"delay": (0, 180), "brightness": (1, 100), "pregame_minutes": (0, 1440),
              "final_minutes": (1, 1440)}[key]
    return max(lo, min(hi, int(v)))


class Board:
    def __init__(self):
        self.lock = threading.RLock()
        self.cfg = dict(DEFAULTS)
        try:
            for k, v in json.loads(CONFIG.read_text()).items():
                if k in DEFAULTS:
                    self.cfg[k] = clean(k, v)
        except FileNotFoundError:
            pass
        except (ValueError, TypeError) as e:
            log("config.json has a problem, using defaults for the rest:", e)
        if self.cfg["show"] == "demo":
            self.cfg["show"] = "auto"
        self.looks = deque()              # (time seen, games) waiting out the delay
        self.games = []                   # what the viewer is allowed to know now
        self.current = None               # game on screen
        self.finals = {}                  # game id -> when its final went up
        self.queue = deque()              # animations waiting to play
        self.demo_start = 0
        self.feed_error = self.pixoo_error = ""
        self.preview = self._png([draw.new()[0]])
        self.dev = None
        self.home_channel = None          # what the Pixoo showed before we took over
        self.last_sent = None
        self.set_bright = self.cfg["brightness"] is not None
        self.retry_at = 0
        self.anim = (0, b"")              # the animation the Pixoo may download
        self.fetched = threading.Event()
        self.anim_failures = 0
        self.stop = threading.Event()

    # ---- settings
    def update(self, changes):
        with self.lock:
            new = {k: clean(k, v) for k, v in changes.items() if k in DEFAULTS}
            if "show" in new:
                self.queue.clear()
                if new["show"] == "demo":
                    self.demo_start = time.time()
                self.current = None
                self.finals.pop(new["show"], None)
            if "pixoo_ip" in new and new["pixoo_ip"] != self.cfg["pixoo_ip"]:
                self.dev, self.retry_at, self.last_sent, self.home_channel = None, 0, None, None
            if "brightness" in new:
                self.set_bright = True
            self.cfg.update(new)
            self.save()

    def save(self):
        tmp = CONFIG.with_suffix(".tmp")
        tmp.write_text(json.dumps(self.cfg, indent=2))
        tmp.replace(CONFIG)

    def test(self, kind):
        with self.lock:
            g = self.current or scores.practice(time.time())
            side = "away" if g["away"]["abbr"] == self.cfg["team"] else "home"
            self.queue.append((kind, side, g))

    # ---- feed
    def poll(self):
        while not self.stop.is_set():
            wait = 60
            try:
                games = scores.fetch()
                now = time.time()
                with self.lock:
                    self.looks.append((now, games))
                    self.feed_error = ""
                if any(g["state"] == "in" or (g["state"] == "pre" and g["start"] - now < 120)
                       for g in games):
                    wait = 6
            except Exception as e:
                self.feed_error = f"Can't reach the score feed: {e}"
                log(self.feed_error)
                wait = 20
            self.stop.wait(wait)

    # ---- choosing what to show
    def pick(self, games):
        show, now = self.cfg["show"], time.time()
        if show == "off":
            return None
        if show == "demo":
            if now - self.demo_start > scores.DEMO_LENGTH:
                self.cfg["show"] = "auto"
                self.save()
            else:
                return scores.practice(self.demo_start)
        elif show != "auto":
            g = next((g for g in games if g["id"] == show), None)
            if g and not self.expired(g):
                return g
            if games:                     # that game is done, go back to your team
                self.cfg["show"] = "auto"
                self.save()
        mine = [g for g in games if self.cfg["team"] in (g["home"]["abbr"], g["away"]["abbr"])]
        for g in mine:
            if g["state"] == "in":
                return g
            if g["state"] == "pre" and g["start"] - now < self.cfg["pregame_minutes"] * 60:
                return g
            # a final only stays up if we were already watching it
            if g["state"] == "post" and g["id"] in self.finals and not self.expired(g):
                return g
        return None

    def expired(self, g):
        if g["state"] != "post":
            return False
        t = self.finals.setdefault(g["id"], time.time())
        return time.time() - t > self.cfg["final_minutes"] * 60

    def step(self, games):
        """Move on to a newer look at the scores and queue any celebrations."""
        old = self.current
        if old and old["state"] == "in":
            g = next((g for g in games if g["id"] == old["id"]), None)
            if g and g["state"] == "post":
                self.finals.setdefault(g["id"], time.time())
        new = self.pick(games)
        for kind, side in scores.big_plays(old, new) if new else []:
            if self.cfg["celebrate"] == "mine" and new["id"] != "demo":
                abbrs = (new["home"]["abbr"], new["away"]["abbr"])
                if self.cfg["team"] in abbrs and new[side]["abbr"] != self.cfg["team"]:
                    continue
            log("play:", kind, new[side]["abbr"], new["away"]["score"], new["home"]["score"])
            self.queue.append((kind, side, new))
        self.current = new

    # ---- output
    @staticmethod
    def _png(frames):
        big = [f.resize((384, 384), 0) for f in frames]
        b = io.BytesIO()
        if len(big) == 1:
            big[0].save(b, "GIF")
        else:
            big[0].save(b, "GIF", save_all=True, append_images=big[1:], duration=draw.FRAME_MS, loop=0)
        return b.getvalue()

    def send(self, frames):
        """Update the web preview always, and the Pixoo if we can reach it."""
        self.preview = self._png(frames)
        self.device(lambda d: d.show(frames, draw.FRAME_MS))

    def animate(self, frames):
        self.preview = self._png(frames)
        self.device(lambda d: self._play(d, frames))

    def _play(self, dev, frames):
        if self.anim_failures < 2:
            self.fetched.clear()
            self.anim = (int(time.time() * 1000), pixoo.make_gif(frames, draw.FRAME_MS))
            dev.play_url(f"http://{dev.my_address()}:{PORT}/anim/{self.anim[0]}.gif")
            # the Pixoo says "ok" even when the download fails, so watch for it ourselves
            if self.fetched.wait(6):
                self.anim_failures = 0
                return
            self.anim_failures += 1
            log("the Pixoo didn't download the animation; sending it frame by frame instead")
        dev.show(frames, draw.FRAME_MS)

    def device(self, action):
        if time.time() < self.retry_at:
            return False
        try:
            if self.dev is None:
                ip = self.cfg["pixoo_ip"] or pixoo.find()
                if not ip:
                    raise OSError("no Pixoo found on this network; enter its IP address below")
                self.dev = pixoo.Pixoo(ip)
                log("using Pixoo at", ip)
            if self.home_channel is None:
                self.home_channel = self.dev.channel()
            if self.set_bright and self.cfg["brightness"] is not None:
                self.dev.brightness(self.cfg["brightness"])
                self.set_bright = False
            action(self.dev)
            self.pixoo_error = ""
            return True
        except Exception as e:
            self.pixoo_error = f"Can't reach the Pixoo: {e}"
            log(self.pixoo_error)
            self.dev, self.retry_at, self.last_sent = None, time.time() + 15, None
            return False

    def release(self):
        """Give the Pixoo back to whatever it was showing before."""
        self.preview = self._png([draw.new()[0]])
        if self.home_channel is None:
            return True
        if self.device(lambda d: d.set_channel(self.home_channel)):
            self.home_channel = None
            return True
        return False

    @staticmethod
    def kickoff(g):
        t = datetime.fromtimestamp(g["start"])
        day = "TODAY" if t.date() == datetime.now().date() else t.strftime("%a %b ") + str(t.day)
        return f"{day}|{t.hour % 12 or 12}:{t.minute:02d}"

    def run(self):
        while not self.stop.wait(0.25):
            try:
                self.tick()
            except Exception as e:
                log("display problem:", repr(e))
                self.stop.wait(2)

    def tick(self):
        with self.lock:
            due = time.time() - self.cfg["delay"]
            moved = False
            while self.looks and self.looks[0][0] <= due:
                self.games = self.looks.popleft()[1]
                self.step(self.games)
                moved = True
            if not moved:
                self.step(self.games)
            job = self.queue.popleft() if self.queue else None
            g = self.current
        if job:
            kind, side, at = job
            self.animate(draw.celebration(kind, at[side], at))
            end = time.time() + ANIMATION_SECONDS.get(kind, 7)
            show = self.cfg["show"]
            while time.time() < end and not self.stop.wait(0.2) and self.cfg["show"] == show:
                pass
            self.last_sent = None
            return
        if g is None:
            if self.last_sent != "released" and time.time() >= self.retry_at and self.release():
                self.last_sent = "released"
            return
        im = draw.scoreboard(g, self.kickoff(g))
        raw = im.tobytes()
        if raw != self.last_sent and time.time() >= self.retry_at:
            self.last_sent = raw
            self.send([im])
        elif self.set_bright:
            self.device(lambda d: None)

    def state(self):
        with self.lock:
            games = []
            for g in sorted(self.games, key=lambda g: ({"in": 0, "pre": 1, "post": 2}.get(g["state"], 3), g["start"])):
                day, _, tm = self.kickoff(g).partition("|")
                games.append({"id": g["id"], "state": g["state"],
                              "when": ("Final" if g["state"] == "post" else f"{day.title()} {tm}"
                                       if g["state"] == "pre" else "Halftime" if g["halftime"]
                                       else f"{draw.period_name(g['period'])} {g['clock']}"),
                              **{s: {"abbr": g[s]["abbr"], "name": g[s]["name"], "score": g[s]["score"],
                                     "color": "#%02x%02x%02x" % draw.palette(g[s])[0]}
                                 for s in ("away", "home")}})
            return {"cfg": self.cfg, "games": games, "current": self.current and self.current["id"],
                    "logos": logos.names(),
                    "feed_error": self.feed_error, "pixoo_error": self.pixoo_error}


def make_handler(board):
    page = (HERE / "remote.html").read_bytes()

    class Handler(BaseHTTPRequestHandler):
        def reply(self, code, body, kind="application/json"):
            if not isinstance(body, bytes):
                body = json.dumps(body).encode()
            self.send_response(code)
            self.send_header("Content-Type", kind)
            self.send_header("Content-Length", str(len(body)))
            self.send_header("Cache-Control", "no-store")
            self.end_headers()
            self.wfile.write(body)

        def do_GET(self):
            path = self.path.split("?")[0]
            if path == "/":
                self.reply(200, page, "text/html; charset=utf-8")
            elif path == "/state":
                self.reply(200, board.state())
            elif path == "/preview.gif":
                self.reply(200, board.preview, "image/gif")
            elif path == f"/anim/{board.anim[0]}.gif":
                self.reply(200, board.anim[1], "image/gif")
                if board.dev and self.client_address[0] == board.dev.ip.split(":")[0]:
                    board.fetched.set()
            else:
                self.reply(404, {"error": "not found"})

        def do_POST(self):
            if self.headers.get("Content-Type") == "image/png" and self.path.startswith("/logo/"):
                return self.add_logo(self.path[6:])
            # requiring JSON stops other websites from quietly posting here
            if self.headers.get("Content-Type") != "application/json":
                return self.reply(415, {"error": "send JSON"})
            try:
                n = int(self.headers.get("Content-Length", 0))
                if not 0 < n < 10000:
                    raise ValueError("bad request size")
                body = json.loads(self.rfile.read(n))
                if self.path == "/settings":
                    board.update(body)
                elif self.path == "/test" and body.get("kind") in KINDS:
                    board.test(body["kind"])
                elif self.path == "/logo/remove":
                    logos.remove(body.get("team"))
                else:
                    raise ValueError("unknown request")
                self.reply(200, board.state())
            except (ValueError, TypeError, AttributeError) as e:
                self.reply(400, {"error": str(e)})

        def add_logo(self, team):
            try:
                n = int(self.headers.get("Content-Length", 0))
                if not 0 < n <= logos.MAX_BYTES:
                    raise ValueError("That image is too large")
                logos.save(team, self.rfile.read(n))
                self.reply(200, board.state())
            except ValueError as e:
                self.reply(400, {"error": str(e)})

        def log_message(self, *a):
            pass

    return Handler


def main():
    board = Board()
    server = ThreadingHTTPServer(("0.0.0.0", PORT), make_handler(board))
    server.daemon_threads = True

    def quit_(*_):
        board.stop.set()
    signal.signal(signal.SIGTERM, quit_)
    signal.signal(signal.SIGINT, quit_)
    threading.Thread(target=board.poll, daemon=True).start()
    threading.Thread(target=server.serve_forever, daemon=True).start()
    log(f"remote is at http://localhost:{PORT} (or this computer's IP address from your phone)")
    board.run()
    board.release()


if __name__ == "__main__":
    sys.exit(main())
