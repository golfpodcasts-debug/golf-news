import datetime as dt, json, unittest
from pathlib import Path
import luma_events as L
CFG = json.loads((Path(__file__).parent / "config.json").read_text(encoding="utf-8"))
NOW = dt.datetime(2027, 1, 1, tzinfo=L.UTC)
def ev(slug, name, start="2027-01-15T17:00:00.000Z", end="2027-01-15T18:00:00.000Z", vis="public", status="approved"):
    return {"status": status, "event": {"url": slug, "name": name, "start_at": start, "end_at": end, "visibility": vis, "location_type": "meet"}}
def run(*e, cfg=CFG, now=NOW): return L.build({"entries": list(e)}, cfg, now, lambda u: "")
class T(unittest.TestCase):
    def test_labels(self):
        x = run(ev("kdlexepn", "Women Connect"))["events"][0]
        self.assertEqual((x["date_label"], x["start_pt"], x["time_label"]), ("Fri, Jan 15", "9 AM PT", "9\u201310 AM PT (12\u20131 PM ET)"))
    def test_utc_midnight_is_still_sunday_pacific(self):
        x = run(ev("4dk4krkc", "U.S. Open Watch Party", "2027-06-21T00:00:00.000Z", "2027-06-21T02:00:00.000Z"))["events"][0]
        self.assertEqual((x["date_label"], x["start_pt"]), ("Sun, Jun 20", "5 PM PT"))
    def test_non_golf_private_and_pending_are_held(self):
        r = run(ev("aaa1", "AI Media OS Live: golf demo"), ev("aaa2", "Dinner"), ev("aaa3", "Golf night", vis="private"), ev("aaa4", "Golf night", status="pending"))
        self.assertEqual((r["events"], r["held"], r["featured"]), ([], ["aaa1", "aaa2", "aaa3", "aaa4"], None))
    def test_featured_then_falls_back_to_next(self):
        late = ev("zzz1", "Golf night", "2027-02-02T20:00:00.000Z", "2027-02-02T21:00:00.000Z"); early = ev("eee1", "Golf morning", "2027-01-05T20:00:00.000Z", "2027-01-05T21:00:00.000Z")
        r = run(late, early, ev("kdlexepn", "Women Connect")); self.assertEqual((r["featured"], r["featured_mode"]), ("kdlexepn", "chosen"))
        r = run(late, early, ev("kdlexepn", "Women Connect"), now=dt.datetime(2027, 1, 16, tzinfo=L.UTC)); self.assertEqual((r["featured"], r["featured_mode"]), ("zzz1", "next"))
    def test_bad_slug_refused(self):
        with self.assertRaises(ValueError): run(ev('x"><script>', "Golf"))
if __name__ == "__main__": unittest.main()
