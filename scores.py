"""Reads ESPN's public NFL scoreboard feed (unofficial) and spots big plays."""
import json
import re
import time
import urllib.request
from datetime import datetime, timezone

# ESPN abbreviation: (name, main color, second color)
TEAMS = {
    "ARI": ("Arizona", "a40227", "ffffff"), "ATL": ("Atlanta", "a71930", "000000"),
    "BAL": ("Baltimore", "29126f", "9e7c0c"), "BUF": ("Buffalo", "00338d", "d50a0a"),
    "CAR": ("Carolina", "0085ca", "000000"), "CHI": ("Chicago", "0b1c3a", "e64100"),
    "CIN": ("Cincinnati", "fb4f14", "000000"), "CLE": ("Cleveland", "472a08", "ff3c00"),
    "DAL": ("Dallas", "002a5c", "b0b7bc"), "DEN": ("Denver", "0a2343", "fc4c02"),
    "DET": ("Detroit", "0076b6", "bbbbbb"), "GB": ("Green Bay", "204e32", "ffb612"),
    "HOU": ("Houston", "00143f", "c41230"), "IND": ("Indianapolis", "003b75", "ffffff"),
    "JAX": ("Jacksonville", "007487", "d7a22a"), "KC": ("Kansas City", "e31837", "ffb612"),
    "LV": ("Las Vegas", "000000", "a5acaf"), "LAC": ("LA Chargers", "0080c6", "ffc20e"),
    "LAR": ("LA Rams", "003594", "ffd100"), "MIA": ("Miami", "008e97", "fc4c02"),
    "MIN": ("Minnesota", "4f2683", "ffc62f"), "NE": ("New England", "002a5c", "c60c30"),
    "NO": ("New Orleans", "d3bc8d", "000000"), "NYG": ("NY Giants", "003c7f", "c9243f"),
    "NYJ": ("NY Jets", "115740", "ffffff"), "PHI": ("Philadelphia", "06424d", "a5acaf"),
    "PIT": ("Pittsburgh", "000000", "ffb612"), "SF": ("San Francisco", "aa0000", "b3995d"),
    "SEA": ("Seattle", "002a5c", "69be28"), "TB": ("Tampa Bay", "bd1c36", "3e3a35"),
    "TEN": ("Tennessee", "4b92db", "002a5c"), "WSH": ("Washington", "5a1414", "ffb612"),
}
ALIASES = {"WAS": "WSH", "LA": "LAR", "JAC": "JAX", "ARZ": "ARI", "OAK": "LV"}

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


def to_goal(g):
    """Yards the offense still has to go for a touchdown, or None if unknown."""
    if g["yard"] is None or not g["ball"]:
        return None
    return 100 - g["yard"] if g["ball"] == g["away"]["id"] else g["yard"]


def in_red_zone(g):
    # no down means a kickoff, a try or a break, not a live drive
    if g["state"] != "in" or g["halftime"] or not g["down"]:
        return False
    n = to_goal(g)
    return n is not None and n <= 20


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


def _sides(abbr):
    """The chosen team at home, against visitors whose color stands apart from theirs."""
    name, color, alt = TEAMS.get(abbr, TEAMS["IND"])
    red = int(color[:2], 16) > 140 and int(color[2:4], 16) < 100
    visitor = ("1f4e8c", "ffffff") if red else ("b3261e", "ffd166")
    return _team("d1", "VIS", "Practice Visitors", *visitor), _team("d2", abbr, name, color, alt)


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


def practice(started, team="IND"):
    away, home = _sides(team)
    t = time.time() - started
    row = max((r for r in _SCRIPT if r[0] <= t), key=lambda r: r[0])
    _, a, h, q, clock, ball, yard, down, dist, kind = row
    over = row is _SCRIPT[-1]
    return {"id": "demo", "start": started, "state": "post" if over else "in", "halftime": False,
            "detail": "Practice", "clock": clock, "period": q, "ball": ball, "down": down,
            "distance": dist, "yard": yard, "redzone": yard is not None and yard <= 20,
            "away": dict(away, score=a, timeouts=2), "home": dict(home, score=h, timeouts=3),
            "play": {"id": str(row[0]), "type": kind, "text": ""}}


# A made-up Sunday for trying Red Zone: ten games, then two drives and a touchdown
_SUNDAY = [("DEN", 17, "KC", 20, 4), ("GB", 21, "DET", 24, 3), ("BUF", 13, "MIA", 10, 3),
           ("SEA", 7, "SF", 7, 2), ("PHI", 28, "DAL", 3, 4), ("TB", 14, "NO", 16, 4),
           ("HOU", 10, "TEN", 6, 3), ("CHI", 0, "MIN", 9, 2), ("NYJ", 3, "NE", 6, 2),
           ("CLE", 13, "PIT", 13, 3)]
REDZONE_DEMO_LENGTH = 75


def practice_redzone(started):
    t = time.time() - started
    games = []
    for i, (a, x, h, y, q) in enumerate(_SUNDAY):
        ball, yard, down, dist = f"z{i}a", 45, "1st & 10", 10
        if i == 0 and 16 <= t < 42:
            yard, down, dist = (84, "2nd & 7", 7) if t < 24 else (91, "3rd & 4", 4) if t < 34 \
                else (97, "1st & Goal", 0)
        if i == 0 and t >= 42:
            x, yard, down = 23, None, ""
        if i == 1 and 26 <= t < 62:
            ball = "z1h"
            yard, down, dist = (18, "1st & 10", 10) if t < 48 else (6, "2nd & Goal", 0)
        games.append({"id": f"demo{i}", "start": started + i, "state": "in", "halftime": False,
                      "detail": "Practice", "clock": f"{14 - i}:{(i * 7) % 60:02d}", "period": q,
                      "ball": ball, "down": down, "distance": dist, "yard": yard,
                      "redzone": False, "play": {"id": "", "type": "", "text": ""},
                      "away": dict(_team(f"z{i}a", a, *TEAMS[a]), score=x, timeouts=3),
                      "home": dict(_team(f"z{i}h", h, *TEAMS[h]), score=y, timeouts=3)})
    return games
