"""Fallen Watch: three stories checked every day in public orbital data.

1. The nuclear graveyard: Soviet RORSAT reactors, their ejected cores and leaked coolant at 850 to 1,000 km,
   the new satellites moving into that band, and this week's close passes from CelesTrak SOCRATES.
2. Neighbours at 128 East: where Yaogan 41, the US GSSAP inspectors and Russia's Cosmos 2589 sit in
   geostationary orbit, and how close Cosmos 2589 is to the satellites beside it.
Standard library only. Writes docs/data/watch.json.
"""
import csv
import io
import json
import math
import sys
import time
import urllib.request
from collections import Counter
from datetime import datetime, timedelta, timezone
from pathlib import Path

UA = "Mozilla/5.0 (compatible; FallenBot/1.0; +https://github.com/Tilakkumar13/fallen)"
GP = "https://celestrak.org/NORAD/elements/gp.php?{q}&FORMAT=json"
R_E, GM = 6378.137, 398600.4418
# US-A (RORSAT) satellites, by Cosmos number (Soviet radar ocean reconnaissance, nuclear powered), plus the two TOPAZ test flights
RORSAT = {367, 402, 469, 516, 626, 651, 654, 723, 724, 785, 860, 861, 952, 954, 1176, 1249, 1266, 1299, 1365, 1372, 1402, 1412,
          1579, 1607, 1670, 1677, 1736, 1771, 1818, 1860, 1867, 1900, 1932}
GEO = [  # (NORAD id or name, label, owner, role)
    (58582, "Yaogan 41", "China", "Large optical satellite. China calls it remote sensing; analysts say it can likely spot large ships."),
    ("USA 324", "USA 324 (GSSAP)", "United States", "Space Force satellite built to inspect other satellites in geostationary orbit."),
    ("USA 325", "USA 325 (GSSAP)", "United States", "Its partner, built for the same job."),
    (64467, "Cosmos 2589", "Russia", "Suspected inspector. Moved about 30 degrees east between July and September 2026."),
    (29272, "JCSAT-3A", "Japan", "Commercial communications satellite (SKY Perfect JSAT)."),
    (43432, "Cosmos 2526", "Russia", "Russian military communications satellite."),
    (43823, "GEO-KOMPSAT-2A", "South Korea", "Korean weather satellite."),
]


def get(url, tries=3):
    for k in range(tries):
        try:
            with urllib.request.urlopen(urllib.request.Request(url, headers={"User-Agent": UA}), timeout=120) as r:
                return r.read()
        except Exception as e:
            err = e
            time.sleep(3 + 3 * k)
    raise err


def gp(q):
    raw = get(GP.format(q=q))
    try:
        return json.loads(raw)
    except Exception:
        return []


def peri_apo(o):
    n = o["MEAN_MOTION"] * 2 * math.pi / 86400
    a = (GM / n ** 2) ** (1 / 3)
    e = o["ECCENTRICITY"]
    return a * (1 - e) - R_E, a * (1 + e) - R_E


def epoch(o):
    return datetime.fromisoformat(o["EPOCH"]).replace(tzinfo=timezone.utc)


def eci(o, t):
    """Two-body position (km) from mean elements at time t. Good to tens of km for geostationary objects over a day."""
    n = o["MEAN_MOTION"] * 2 * math.pi / 86400
    a = (GM / n ** 2) ** (1 / 3)
    e, i = o["ECCENTRICITY"], math.radians(o["INCLINATION"])
    raan, w = math.radians(o["RA_OF_ASC_NODE"]), math.radians(o["ARG_OF_PERICENTER"])
    M = math.radians(o["MEAN_ANOMALY"]) + n * (t - epoch(o)).total_seconds()
    E = M
    for _ in range(8):
        E = E - (E - e * math.sin(E) - M) / (1 - e * math.cos(E))
    nu = 2 * math.atan2(math.sqrt(1 + e) * math.sin(E / 2), math.sqrt(1 - e) * math.cos(E / 2))
    r = a * (1 - e * math.cos(E))
    u = w + nu
    x = r * (math.cos(raan) * math.cos(u) - math.sin(raan) * math.sin(u) * math.cos(i))
    y = r * (math.sin(raan) * math.cos(u) + math.cos(raan) * math.sin(u) * math.cos(i))
    z = r * math.sin(u) * math.sin(i)
    return x, y, z


def gmst(t):
    jd = t.timestamp() / 86400 + 2440587.5
    return math.radians((280.46061837 + 360.98564736629 * (jd - 2451545.0)) % 360)


def longitude(o, t):
    x, y, _ = eci(o, t)
    return (math.degrees(math.atan2(y, x) - gmst(t)) + 540) % 360 - 180


def graveyard(now):
    cosmos = gp("NAME=COSMOS")
    coolant = gp("NAME=COOLANT")
    objs = []
    cores = {int(o["OBJECT_NAME"].split()[1]) for o in cosmos if "FUEL CORE" in o["OBJECT_NAME"]}
    for o in cosmos:
        p = o["OBJECT_NAME"].split()
        if len(p) < 2 or p[0] != "COSMOS" or not p[1].isdigit() or int(p[1]) not in RORSAT or "COOLANT" in o["OBJECT_NAME"]:
            continue
        lo, hi = peri_apo(o)
        if not 600 < lo < 1100:
            continue
        num = int(p[1])
        kind = ("core" if "FUEL CORE" in o["OBJECT_NAME"] else "debris" if "DEB" in o["OBJECT_NAME"]
                else "hull" if num in cores else "reactor aboard")
        objs.append({"id": o["NORAD_CAT_ID"], "name": o["OBJECT_NAME"].title().replace("Cosmos", "Cosmos"), "kind": kind,
                     "perigee": round(lo), "apogee": round(hi), "inc": round(o["INCLINATION"], 1)})
    ids = {o["id"] for o in objs} | {o["NORAD_CAT_ID"] for o in coolant}
    # this week's close approaches (under 5 km) from CelesTrak SOCRATES
    rows = []
    for r in csv.DictReader(io.StringIO(get("https://celestrak.org/SOCRATES/sort-minRange.csv").decode("utf-8", "replace"))):
        a, b = int(r["NORAD_CAT_ID_1"]), int(r["NORAD_CAT_ID_2"])
        if a in ids or b in ids:
            rows.append({"a": r["OBJECT_NAME_1"].split(" [")[0], "b": r["OBJECT_NAME_2"].split(" [")[0], "tca": r["TCA"][:16],
                         "m": round(float(r["TCA_RANGE"]) * 1000), "kms": round(float(r["TCA_RELATIVE_SPEED"]), 1)})
    rows.sort(key=lambda r: r["m"])
    # who is moving into the band: active satellites that stay between 870 and 1,000 km, by launch year
    by_year, who = Counter(), {}
    for o in gp("GROUP=active"):
        lo, hi = peri_apo(o)
        if lo >= 870 and hi <= 1000:
            y = o["OBJECT_ID"][:4]
            by_year[y] += 1
            n = o["OBJECT_NAME"].upper()
            grp = ("us" if n.startswith(("PRAETORIAN", "SDA")) else
                   "china" if n.startswith(("QIANFAN", "HULIANWANG", "GUOWANG", "CENTISPACE", "TIANQI", "GJZ", "YAOGAN", "SHIYAN", "CHUANGXIN")) else "other")
            who.setdefault(y, Counter())[grp] += 1
    years = [str(y) for y in range(2016, now.year + 1)]
    kinds = Counter(o["kind"] for o in objs)
    return {"objects": objs, "kinds": dict(kinds), "reactors": kinds["core"] + kinds["reactor aboard"], "coolant": len(coolant),
            "band": [{"year": y, "n": by_year.get(y, 0), **dict(who.get(y, {}))} for y in years],
            "passes": {"count": len(rows), "under1km": sum(r["m"] < 1000 for r in rows), "closest": rows[:6]}}


def neighbours(now):
    sats = []
    for key, label, owner, role in GEO:
        found = gp(f"CATNR={key}") if isinstance(key, int) else [o for o in gp("NAME=" + key.replace(" ", "%20")) if o["OBJECT_NAME"] == key]
        if not found:
            continue
        o = found[0]
        sats.append({"id": o["NORAD_CAT_ID"], "name": label, "owner": owner, "role": role, "lon": round(longitude(o, now), 2),
                     "drift": round((o["MEAN_MOTION"] - 1.00273791) * 360, 3), "inc": round(o["INCLINATION"], 2),
                     "epoch": o["EPOCH"][:10], "_o": o})
    by = {s["id"]: s for s in sats}
    pairs = []
    for a, b in [(64467, 29272), (64467, 43432), (64467, 43823), (64467, None), (58582, None)]:
        if a not in by:
            continue
        others = [b] if b else [s["id"] for s in sats if s["owner"] == "United States"]
        for bb in others:
            if bb not in by:
                continue
            d = sorted(math.dist(eci(by[a]["_o"], now + timedelta(minutes=10 * k)), eci(by[bb]["_o"], now + timedelta(minutes=10 * k))) for k in range(144))
            pairs.append({"a": by[a]["name"], "b": by[bb]["name"], "min": round(d[0]), "median": round(d[len(d) // 2]), "max": round(d[-1])})
    for s in sats:
        s.pop("_o")
    return {"sats": sats, "pairs": pairs}


def main(out):
    now = datetime.now(timezone.utc).replace(microsecond=0)
    if Path(out).exists() and "--force" not in sys.argv:   # the refresh runs every 3 hours; these stories only need two updates a day
        try:
            last = datetime.strptime(json.loads(Path(out).read_text())["updated"], "%Y-%m-%dT%H:%MZ").replace(tzinfo=timezone.utc)
            if now - last < timedelta(hours=11):
                print("watch.json is fresh, skipping"); return
        except Exception:
            pass
    data = {"updated": now.strftime("%Y-%m-%dT%H:%MZ")}
    for k, f in (("graveyard", graveyard), ("neighbours", neighbours)):
        try:
            data[k] = f(now)
        except Exception as e:
            print(f"{k} failed: {e}", file=sys.stderr)
    if Path(out).exists() and len(data) < 3:   # keep yesterday's numbers for a story that failed today
        old = json.loads(Path(out).read_text())
        for k in ("graveyard", "neighbours"):
            data.setdefault(k, old.get(k))
    Path(out).write_text(json.dumps(data, separators=(",", ":")))
    g, nb = data.get("graveyard") or {}, data.get("neighbours") or {}
    print(f"graveyard: {g.get('reactors')} reactors, {g.get('coolant')} coolant pieces, {g.get('passes', {}).get('count')} passes; neighbours: {len(nb.get('sats', []))} sats")


if __name__ == "__main__":
    main(sys.argv[1] if len(sys.argv) > 1 else "docs/data/watch.json")
