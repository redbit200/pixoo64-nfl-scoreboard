"""Reads ESPN's public NFL scoreboard feed (unofficial) and spots big plays."""
import json
import re
import time
import urllib.request
from datetime import datetime, timezone

URL = "https://site.api.espn.com/apis/site/v2/sports/football/nfl/scoreboard"


def fetch():
    req = urllib.request.Request(URL, headers={"User-Agent": "pixoo-nfl/1.0 (home scoreboard)"})
    with urllib.request.urlopen(req, timeout=10) as r:
        return parse(json.load(r))


def _int(v, default=0):
    try:
        return int(v)
    except (TypeError, ValueError):
        return default


def parse(data):
    """One malformed game is skipped rather than taking the whole board down."""
    games = []
    for ev in data.get("events") or []:
        try:
            games.append(parse_event(ev))
        except (KeyError, IndexError, ValueError, TypeError, AttributeError) as e:
            print("skipped a game in the feed:", repr(e), flush=True)
    return games


def parse_event(ev):
    comp = ev["competitions"][0]
    status = comp.get("status") or ev["status"]
    sit = comp.get("situation") or {}
    g = {"id": str(ev["id"]),
         "start": datetime.strptime(ev["date"].replace("Z", "")[:16], "%Y-%m-%dT%H:%M")
         .replace(tzinfo=timezone.utc).timestamp(),
         "state": status["type"]["state"],
         "halftime": status["type"].get("name") == "STATUS_HALFTIME",
         "detail": status["type"].get("shortDetail", ""),
         "clock": status.get("displayClock") or "0:00",
         "period": _int(status.get("period"))}
    for c in comp["competitors"]:
        t = c["team"]
        side = c["homeAway"]
        g[side] = {"id": str(t["id"]), "abbr": t.get("abbreviation", "???"),
                   "name": t.get("displayName", ""), "color": t.get("color"),
                   "alt": t.get("alternateColor"), "score": _int(c.get("score")),
                   "timeouts": sit.get(side + "Timeouts")}
    g["home"], g["away"]                      # both sides must be present
    g["ball"] = str(sit.get("possession") or "") or None
    g["down"] = sit.get("shortDownDistanceText") or ""
    g["distance"] = _int(sit.get("distance"))
    if "goal" in g["down"].lower():
        g["distance"] = 0
    g["redzone"] = bool(sit.get("isRedZone"))
    g["yard"] = yards_from_away_goal(sit.get("possessionText"), g)
    lp = sit.get("lastPlay") or {}
    g["play"] = {"id": str(lp.get("id") or ""), "type": (lp.get("type") or {}).get("text") or "",
                 "text": lp.get("text") or ""}
    return g


def yards_from_away_goal(txt, g):
    """'IND 35' -> distance from the away team's goal line."""
    if not txt:
        return None
    m = re.fullmatch(r"\s*([A-Z]+)?\s*(\d+)\s*", txt)
    if not m:
        return None
    n = int(m[2])
    if n == 50:
        return 50
    if m[1] == g["away"]["abbr"]:
        return n
    return 100 - n if m[1] == g["home"]["abbr"] else None


def big_plays(old, new):
    """Compare two looks at the same game. Returns [(kind, 'home'|'away'), ...]."""
    if not old or old["id"] != new["id"]:
        return []
    out = []
    kind_text = new["play"]["type"].lower()
    fresh = new["play"]["id"] and new["play"]["id"] != old["play"]["id"]
    scored = False
    for side in ("away", "home"):
        delta = new[side]["score"] - old[side]["score"]
        if delta <= 0:                        # nothing, or a score taken off the board
            continue
        scored = True
        if delta >= 6:
            out.append(("td", side))
        elif delta == 3:
            out.append(("fg", side))
        elif delta == 1:
            out.append(("pat", side))
        elif delta == 2:
            safety = "safety" in kind_text or "safety" in new["play"]["text"].lower()
            out.append(("safety" if safety else "two", side))
    if fresh and not scored and old["state"] == "in":
        kind = ("int" if "interception" in kind_text else
                "fumble" if "fumble recovery (opponent)" in kind_text else None)
        if kind and "nullified" not in new["play"]["text"].lower():
            side = next((s for s in ("home", "away") if new[s]["id"] == new["ball"]), None)
            if side:
                out.append((kind, side))
    if old["state"] == "in" and new["state"] == "post":
        a, h = new["away"]["score"], new["home"]["score"]
        if a != h:
            out.append(("win", "away" if a > h else "home"))
    return out


# ------------------------------------------------------------------ practice game

def _team(i, abbr, name, color, alt):
    return {"id": i, "abbr": abbr, "name": name, "color": color, "alt": alt}


_AWAY = _team("d1", "VIS", "Practice Visitors", "b3261e", "ffd166")
_HOME = _team("d2", "IND", "Practice Indy", "003b75", "ffffff")
# seconds in, away, home, quarter, clock, ball, yard, down, distance, play type
_SCRIPT = [
    (0, 0, 0, 1, "15:00", "d2", 70, "1st & 10", 10, ""),
    (8, 0, 0, 1, "12:41", "d2", 44, "2nd & 6", 6, "Rush"),
    (16, 0, 0, 1, "9:58", "d2", 8, "1st & Goal", 0, "Pass Reception"),
    (24, 0, 6, 1, "9:12", "d2", None, "", 0, "Passing Touchdown"),
    (38, 0, 7, 1, "9:12", "d1", 25, "1st & 10", 10, "Extra Point Good"),
    (52, 0, 7, 2, "6:30", "d1", 71, "4th & 5", 5, "Rush"),
    (60, 3, 7, 2, "6:24", "d2", 75, "1st & 10", 10, "Field Goal Good"),
    (76, 3, 7, 3, "11:02", "d1", 40, "3rd & 9", 9, "Rush"),
    (84, 3, 7, 3, "10:50", "d2", 55, "1st & 10", 10, "Pass Interception Return"),
    (98, 3, 7, 4, "2:00", "d2", 18, "3rd & 2", 2, "Rush"),
    (106, 3, 7, 4, "0:00", None, None, "", 0, "End of Game"),
]
DEMO_LENGTH = 130


def practice(started):
    t = time.time() - started
    row = max((r for r in _SCRIPT if r[0] <= t), key=lambda r: r[0])
    _, a, h, q, clock, ball, yard, down, dist, kind = row
    over = row is _SCRIPT[-1]
    return {"id": "demo", "start": started, "state": "post" if over else "in", "halftime": False,
            "detail": "Practice", "clock": clock, "period": q, "ball": ball, "down": down,
            "distance": dist, "yard": yard, "redzone": yard is not None and yard <= 20,
            "away": dict(_AWAY, score=a, timeouts=2), "home": dict(_HOME, score=h, timeouts=3),
            "play": {"id": str(row[0]), "type": kind, "text": ""}}
