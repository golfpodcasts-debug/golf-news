"""Luma calendar -> feed/events.json for golfpodcasts.org (LSOS EC00218). Public data only, no key, standard library only.

The website reads feed/events.json in the visitor's browser. Safety rules:
 - any failed or malformed read keeps the last good feed (exit 0 with a warning);
 - if Luma suddenly reports no events while the feed still lists two or more upcoming ones, the last feed is kept;
 - only public, approved events that match show_if and not hide_if appear; the rest are listed in "held" (slug only).
"""
import datetime as dt, json, re, sys, urllib.request
from pathlib import Path
from zoneinfo import ZoneInfo

ROOT = Path(__file__).resolve().parent.parent
OUT = ROOT / "feed" / "events.json"
API = "https://api.luma.com/calendar/get-items?calendar_api_id={}&period=future&pagination_limit=50"
UTC, PT, ET = dt.timezone.utc, ZoneInfo("America/Los_Angeles"), ZoneInfo("America/New_York")


def fetch(url):
    with urllib.request.urlopen(urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0"}), timeout=30) as r:
        return r.read().decode("utf-8")


def ts(s):
    return dt.datetime.fromisoformat(s.replace("Z", "+00:00")).astimezone(UTC)


def clock(d):
    return f"{d.hour % 12 or 12}" + (f":{d.minute:02d}" if d.minute else ""), "AM" if d.hour < 12 else "PM"


def span(a, b, zone, label):
    (x, p), (y, q) = clock(a.astimezone(zone)), clock(b.astimezone(zone))
    return f"{x}{'' if p == q else ' ' + p}\u2013{y} {q} {label}"


def text_of(node):
    if not isinstance(node, dict):
        return ""
    return node.get("text", "") + "".join(text_of(c) for c in node.get("content") or []) + ("\n" if node.get("type") in ("paragraph", "heading") else "")


def summary_of(page):
    """First real sentence or two of the description, at most 200 characters."""
    m = re.search(r'id="__NEXT_DATA__"[^>]*>(.*?)</script>', page, re.S)
    if not m:
        return ""
    d = json.loads(m.group(1))["props"]["pageProps"]["initialData"]["data"]
    for line in text_of(d.get("description_mirror") or {}).splitlines():
        line = line.strip()
        if len(line) >= 60 and line.isascii() or len(line) >= 60 and not re.search(r"[\U0001D400-\U0001D7FF]", line):
            out = ""
            for s in re.split(r"(?<=[.!?])\s+", line):
                if out and len(out) + len(s) > 200:
                    break
                out = (out + " " + s).strip()
            return out if len(out) <= 260 else out[:200].rsplit(" ", 1)[0] + "..."
    return ""


def build(raw, cfg, now, get_page):
    events, held = [], []
    for e in raw["entries"]:
        v = e["event"]
        slug, name, start, end = v["url"], v["name"].strip(), ts(v["start_at"]), ts(v["end_at"])
        if not re.fullmatch(r"[A-Za-z0-9_-]{3,60}", slug):
            raise ValueError(f"odd slug {slug!r}")
        if end <= now:
            continue
        ok = (v.get("visibility") == "public" and e.get("status", "approved") == "approved" and slug not in cfg["hide"]
              and re.search(cfg["show_if"], name, re.I) and not re.search(cfg["hide_if"], name, re.I))
        if not ok:
            held.append(slug)
            continue
        o = cfg["overrides"].get(slug, {})
        try:
            summary = o.get("summary") or summary_of(get_page("https://luma.com/" + slug))
        except Exception:
            summary = ""
        p = start.astimezone(PT)
        geo = (v.get("geo_address_info") or {}) if v.get("location_type") == "offline" else {}
        where = geo.get("city_state") or geo.get("city") or ("Online" if v.get("location_type") in ("meet", "zoom", "online", "missing") else "See Luma")
        events.append({"slug": slug, "url": "https://luma.com/" + slug, "title": o.get("title") or name, "luma_title": name, "summary": summary,
                       "start": start.isoformat(), "end": end.isoformat(), "date_pt": p.strftime("%Y-%m-%d"), "day": p.day, "month": p.strftime("%b"),
                       "month_year": p.strftime("%b %Y"), "weekday": p.strftime("%A"), "date_label": f"{p.strftime('%a, %b')} {p.day}",
                       "start_pt": " ".join(clock(p)) + " PT", "start_et": " ".join(clock(start.astimezone(ET))) + " ET", "banner_title": o.get("banner_title") or o.get("title") or name, "time_label": f"{span(start, end, PT, 'PT')} ({span(start, end, ET, 'ET')})", "where": where})
    events.sort(key=lambda x: x["start"])
    slugs = [x["slug"] for x in events]
    pick = cfg.get("featured") if cfg.get("featured") in slugs else (slugs[0] if slugs else None)
    return {"schema": 1, "source": "luma", "featured": pick, "featured_mode": "chosen" if pick and pick == cfg.get("featured") else "next", "held": held, "events": events}


def main():
    cfg = json.loads((ROOT / "events" / "config.json").read_text(encoding="utf-8"))
    now = dt.datetime.now(UTC)
    old = json.loads(OUT.read_text(encoding="utf-8")) if OUT.exists() else None
    try:
        raw = json.loads(fetch(API.format(cfg["calendar_id"])))
        if raw.get("has_more"):
            raise ValueError("more than one page of events; add paging")
        new = build(raw, cfg, now, fetch)
    except Exception as e:
        print(f"::warning::Luma read failed, last feed kept: {type(e).__name__}: {e}")
        return 0
    if old and not new["events"] and sum(ts(x["end"]) > now for x in old["events"]) >= 2:
        print("::warning::Luma returned no events; last feed kept")
        return 0
    # A failed page read must not blank a summary that was there before.
    before = {x["slug"]: x for x in (old or {}).get("events", [])}
    for x in new["events"]:
        if not x["summary"] and x["slug"] in before:
            x["summary"] = before[x["slug"]]["summary"]
    if old and {k: v for k, v in old.items() if k != "changed_at"} == new:
        print(f"no change: {len(new['events'])} events, featured {new['featured']}")
        return 0
    new["changed_at"] = now.isoformat(timespec="seconds")
    OUT.parent.mkdir(exist_ok=True)
    OUT.write_text(json.dumps(new, indent=1, ensure_ascii=False) + "\n", encoding="utf-8")
    print(f"updated: {len(new['events'])} events, featured {new['featured']}, held {new['held']}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
