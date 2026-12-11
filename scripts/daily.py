"""Daily run: find Ottawa businesses in the niche with no website, build a demo site for each,
and add one row per business to the Google Sheet.

Runs on GitHub Actions. Reads:
  secrets  PLACES_API_KEY, GOOGLE_SERVICE_ACCOUNT_JSON, SHEET_ID
  vars     NICHE, LOCATIONS (separated by ;), DAILY_COUNT, MAPS_BROWSER_KEY (optional), SITE_BASE
"""
import csv
import datetime as dt
import json
import math
import os
import sys
import time
from pathlib import Path
from zoneinfo import ZoneInfo

import requests

sys.path.insert(0, str(Path(__file__).parent))
from site_builder import render  # noqa: E402

ROOT = Path(__file__).resolve().parent.parent
SITE = ROOT / "site"
DATA = ROOT / "data"
USED = DATA / "used_place_ids.json"
LOG = DATA / "leads.csv"

NICHE = os.environ.get("NICHE") or "snow removal"
LOCATIONS = [l.strip() for l in (os.environ.get("LOCATIONS") or
             "Ottawa, ON;Barrhaven, Ottawa, ON;Nepean, Ottawa, ON;Manotick, ON;"
             "Orleans, Ottawa, ON;Cumberland, ON;Kanata, Ottawa, ON;Stittsville, ON").split(";") if l.strip()]
DAILY_COUNT = int(os.environ.get("DAILY_COUNT") or 30)
MAX_REQUESTS = int(os.environ.get("MAX_REQUESTS") or 28)   # Google quota is 30 text searches a day
BROWSER_KEY = os.environ.get("MAPS_BROWSER_KEY", "")
SITE_BASE = (os.environ.get("SITE_BASE") or "https://silvamar567.github.io/demo-sites").rstrip("/")
OTTAWA = (45.4215, -75.6972)
MAX_KM = 45
SOCIAL = ("facebook.com", "instagram.com", "fb.me", "linktr.ee", "tiktok.com", "kijiji.ca", "x.com", "twitter.com")
QUERY_VARIANTS = ["{niche} in {loc}", "snow plowing in {loc}", "driveway snow clearing in {loc}"]

FIELDS = ",".join("places." + f for f in [
    "id", "displayName", "formattedAddress", "location", "nationalPhoneNumber", "internationalPhoneNumber",
    "rating", "userRatingCount", "googleMapsUri", "websiteUri", "businessStatus", "regularOpeningHours",
    "primaryTypeDisplayName",
]) + ",nextPageToken"


def km(a, b):
    p1, p2 = math.radians(a[0]), math.radians(b[0])
    dp, dl = p2 - p1, math.radians(b[1] - a[1])
    h = math.sin(dp / 2) ** 2 + math.cos(p1) * math.cos(p2) * math.sin(dl / 2) ** 2
    return 12742 * math.asin(math.sqrt(h))


class Search:
    def __init__(self, key, session=None):
        self.key, self.calls, self.s = key, 0, session or requests.Session()

    def page(self, query, token=None):
        if self.calls >= MAX_REQUESTS:
            return None
        self.calls += 1
        body = {"textQuery": query, "pageSize": 20, "regionCode": "CA", "languageCode": "en",
                "locationBias": {"circle": {"center": {"latitude": OTTAWA[0], "longitude": OTTAWA[1]}, "radius": 50000.0}}}
        if token:
            body["pageToken"] = token
        r = self.s.post("https://places.googleapis.com/v1/places:searchText", json=body, timeout=30,
                        headers={"X-Goog-Api-Key": self.key, "X-Goog-FieldMask": FIELDS})
        if r.status_code == 429:
            print("Daily search limit reached; stopping searches.")
            self.calls = MAX_REQUESTS
            return None
        r.raise_for_status()
        return r.json()


def classify(place):
    """Returns (keep, social_link)."""
    if place.get("businessStatus", "OPERATIONAL") != "OPERATIONAL":
        return False, ""
    if not place.get("nationalPhoneNumber"):
        return False, ""
    loc = place.get("location")
    if not loc or km(OTTAWA, (loc["latitude"], loc["longitude"])) > MAX_KM:
        return False, ""
    site = (place.get("websiteUri") or "").lower()
    if not site:
        return True, ""
    if any(s in site for s in SOCIAL):
        return True, place["websiteUri"]
    return False, ""


def find_leads(search, used):
    leads, seen_ids, seen_phones = [], set(used), set()
    for variant in QUERY_VARIANTS:
        for loc in LOCATIONS:
            token = None
            for _ in range(3):  # up to 3 pages (60 results) per query
                res = search.page(variant.format(niche=NICHE, loc=loc), token)
                if res is None:
                    return leads
                for p in res.get("places", []):
                    if p["id"] in seen_ids:
                        continue
                    seen_ids.add(p["id"])
                    keep, social = classify(p)
                    phone = p.get("nationalPhoneNumber", "")
                    if not keep or phone in seen_phones:
                        continue
                    seen_phones.add(phone)
                    p["_social"] = social
                    leads.append(p)
                    if len(leads) >= DAILY_COUNT:
                        return leads
                token = res.get("nextPageToken")
                if not token:
                    break
                time.sleep(1.5)
    return leads


def sheets_append(rows):
    from google.oauth2 import service_account
    from google.auth.transport.requests import AuthorizedSession
    info = json.loads(os.environ["GOOGLE_SERVICE_ACCOUNT_JSON"])
    creds = service_account.Credentials.from_service_account_info(
        info, scopes=["https://www.googleapis.com/auth/spreadsheets"])
    sess = AuthorizedSession(creds)
    url = (f"https://sheets.googleapis.com/v4/spreadsheets/{os.environ['SHEET_ID']}/values/Leads!A:J:append"
           "?valueInputOption=USER_ENTERED&insertDataOption=INSERT_ROWS")
    r = sess.post(url, json={"values": rows}, timeout=30)
    r.raise_for_status()


def main(dry_run=False, search=None):
    DATA.mkdir(exist_ok=True)
    used = json.loads(USED.read_text()) if USED.exists() else []
    search = search or Search(os.environ["PLACES_API_KEY"])
    leads = find_leads(search, used)
    print(f"Searches used: {search.calls}. New businesses without a website: {len(leads)}")
    today = dt.datetime.now(ZoneInfo("America/Toronto")).date().isoformat()
    rows, taken = [], {p.name for p in SITE.iterdir() if p.is_dir()} if SITE.exists() else set()
    for p in leads:
        ctx, html = render(p, browser_key=BROWSER_KEY, site_base=SITE_BASE)
        slug, n = ctx["slug"], 2
        while slug in taken:
            slug, n = f"{ctx['slug']}-{n}", n + 1
        taken.add(slug)
        out = SITE / slug / "index.html"
        out.parent.mkdir(parents=True, exist_ok=True)
        out.write_text(html, encoding="utf-8")
        url = f"{SITE_BASE}/{slug}/"
        rows.append([today, ctx["name"], (p.get("primaryTypeDisplayName") or {}).get("text", ""),
                     ctx["address"], ctx["phone_display"], p["_social"], ctx["maps_url"], url, "New", ""])
        used.append(p["id"])
        print(f"  {ctx['name']}  ->  {url}")
    if rows and not dry_run:
        sheets_append(rows)
    USED.write_text(json.dumps(used, indent=0))
    new_log = not LOG.exists()
    with LOG.open("a", newline="", encoding="utf-8") as f:
        w = csv.writer(f)
        if new_log:
            w.writerow(["Date", "Business", "Category", "Address", "Phone", "Social link", "Google Business Profile", "Demo site", "Status", "Notes"])
        w.writerows(rows)
    return rows


if __name__ == "__main__":
    main(dry_run="--dry-run" in sys.argv)
