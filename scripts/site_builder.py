"""Turns one Google Places (New) result into a demo website (index.html)."""
import json
import math
import re
import unicodedata
from pathlib import Path

from jinja2 import Environment, FileSystemLoader, select_autoescape

ROOT = Path(__file__).resolve().parent.parent
TEMPLATES = ROOT / "templates"

BRAND = {
    "name": "Ottawa Web SEO",
    "phone_display": "343-580-9099",
    "phone_tel": "+13435809099",
}

# Approximate centres of Ottawa communities, used to describe each service area.
NEIGHBOURHOODS = [
    ("Barrhaven", 45.2733, -75.7372), ("Nepean", 45.3420, -75.7470),
    ("Manotick", 45.2260, -75.6830), ("Kanata", 45.3088, -75.8987),
    ("Stittsville", 45.2590, -75.9220), ("Orléans", 45.4690, -75.5150),
    ("Cumberland", 45.5170, -75.4030), ("Riverside South", 45.2700, -75.6860),
    ("Findlay Creek", 45.3170, -75.6100), ("Gloucester", 45.3500, -75.6000),
    ("Alta Vista", 45.3870, -75.6550), ("Westboro", 45.3950, -75.7530),
    ("The Glebe", 45.4000, -75.6880), ("Centretown", 45.4150, -75.6970),
    ("Vanier", 45.4370, -75.6620), ("Bells Corners", 45.3200, -75.8300),
    ("Greely", 45.2620, -75.5560), ("Navan", 45.4200, -75.4220),
    ("Beacon Hill", 45.4520, -75.6000), ("Carp", 45.3480, -76.0430),
    ("Richmond", 45.1930, -75.8370), ("Osgoode", 45.1480, -75.5990),
    ("Kars", 45.1350, -75.6470), ("Metcalfe", 45.2330, -75.4650),
]

DAYS_EN = ["Sunday", "Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday"]
DAYS_FR = ["Dimanche", "Lundi", "Mardi", "Mercredi", "Jeudi", "Vendredi", "Samedi"]


def slugify(text):
    text = unicodedata.normalize("NFKD", text).encode("ascii", "ignore").decode()
    return re.sub(r"[^a-z0-9]+", "-", text.lower()).strip("-")[:60]


def _km(lat1, lng1, lat2, lng2):
    r = 6371
    p1, p2 = math.radians(lat1), math.radians(lat2)
    dp, dl = p2 - p1, math.radians(lng2 - lng1)
    a = math.sin(dp / 2) ** 2 + math.cos(p1) * math.cos(p2) * math.sin(dl / 2) ** 2
    return 2 * r * math.asin(math.sqrt(a))


def service_area(lat, lng):
    ranked = sorted(NEIGHBOURHOODS, key=lambda n: _km(lat, lng, n[1], n[2]))
    home = ranked[0][0]
    nearby = [n[0] for n in ranked[1:7] if _km(lat, lng, n[1], n[2]) < 15][:5]
    return home, nearby


def _fmt_time(h, m, lang):
    if lang == "fr":
        return f"{h} h {m:02d}" if m else f"{h} h"
    suffix = "am" if h < 12 else "pm"
    h12 = h % 12 or 12
    return f"{h12}:{m:02d} {suffix}" if m else f"{h12} {suffix}"


def format_hours(opening):
    """Returns (is_24_7, rows) where rows = [(day_en, day_fr, text_en, text_fr)], Monday first."""
    if not opening or not opening.get("periods"):
        return False, []
    periods = opening["periods"]
    if len(periods) == 1 and "close" not in periods[0]:
        return True, []
    by_day = {d: [] for d in range(7)}
    for p in periods:
        o, c = p["open"], p.get("close")
        if not c:
            continue
        en = f"{_fmt_time(o['hour'], o.get('minute', 0), 'en')} – {_fmt_time(c['hour'], c.get('minute', 0), 'en')}"
        fr = f"{_fmt_time(o['hour'], o.get('minute', 0), 'fr')} à {_fmt_time(c['hour'], c.get('minute', 0), 'fr')}"
        if (o["hour"], o.get("minute", 0)) == (0, 0) and (c["hour"], c.get("minute", 0)) == (0, 0) or \
           (o["hour"], o.get("minute", 0)) == (0, 0) and (c["hour"], c.get("minute", 0)) == (23, 59):
            en, fr = "Open 24 hours", "Ouvert 24 h"
        by_day[o["day"]].append((en, fr))
    rows = []
    for d in [1, 2, 3, 4, 5, 6, 0]:
        slots = by_day[d]
        if slots:
            rows.append((DAYS_EN[d], DAYS_FR[d], ", ".join(s[0] for s in slots), ", ".join(s[1] for s in slots)))
        else:
            rows.append((DAYS_EN[d], DAYS_FR[d], "Closed", "Fermé"))
    return False, rows


DAY_ABBR_EN = ["Sun", "Mon", "Tue", "Wed", "Thu", "Fri", "Sat"]
DAY_ABBR_FR = ["dim.", "lun.", "mar.", "mer.", "jeu.", "ven.", "sam."]


def hours_summary(is_247, rows):
    """Short hours line for the hero corner, e.g. 'Mon–Fri 6 am – 8 pm, Sat 7 am – 5 pm'."""
    if is_247:
        return "Open 24/7", "Ouvert 24 h sur 24, 7 j sur 7"
    if not rows:
        return "", ""
    order = [1, 2, 3, 4, 5, 6, 0]
    groups = []
    for idx, (_, _, t_en, t_fr) in enumerate(rows):
        if t_en == "Closed":
            continue
        if groups and groups[-1][2] == t_en and groups[-1][1] == idx - 1:
            groups[-1][1] = idx
        else:
            groups.append([idx, idx, t_en, t_fr])
    def label(g, abbr):
        a, b = abbr[order[g[0]]], abbr[order[g[1]]]
        return a if a == b else f"{a}–{b}"
    en = ", ".join(f"{label(g, DAY_ABBR_EN)} {g[2]}" for g in groups[:2])
    fr = ", ".join(f"{label(g, DAY_ABBR_FR)} {g[3]}" for g in groups[:2])
    return en, fr


def business_context(place, browser_key="", site_base=""):
    name = place["displayName"]["text"]
    lat, lng = place["location"]["latitude"], place["location"]["longitude"]
    home, nearby = service_area(lat, lng)
    is_247, hours = format_hours(place.get("regularOpeningHours"))
    phone = place.get("nationalPhoneNumber", "")
    tel = re.sub(r"[^\d+]", "", place.get("internationalPhoneNumber", "") or phone)
    rating = place.get("rating")
    count = place.get("userRatingCount", 0)
    return {
        "place_id": place["id"],
        "name": name,
        "slug": f"{slugify(name)}-{slugify(home)}",
        "address": place.get("formattedAddress", ""),
        "phone_display": phone,
        "phone_tel": tel,
        "rating": rating,
        "rating_text": f"{rating:.1f}" if rating else "",
        "show_rating": bool(rating and rating >= 4.0 and count >= 3),
        "review_count": count,
        "is_247": is_247,
        "hours_short_en": hours_summary(is_247, hours)[0],
        "hours_short_fr": hours_summary(is_247, hours)[1],
        "hours": hours,
        "area": home,
        "open_days": list(range(7)) if (is_247 or not hours) else [
            [1, 2, 3, 4, 5, 6, 0][i] for i, r in enumerate(hours) if r[2] != "Closed"],
        "nearby": nearby,
        "maps_url": place.get("googleMapsUri", ""),
        "lat": lat,
        "lng": lng,
        "browser_key": browser_key,
        "brand": BRAND,
        "site_base": site_base,
    }


_env = Environment(loader=FileSystemLoader(TEMPLATES), autoescape=select_autoescape(["html"]))


def render(place, template="snow.html", browser_key="", site_base="", preview_data=None):
    ctx = business_context(place, browser_key, site_base)
    ctx["preview_json"] = json.dumps(preview_data) if preview_data else ""
    return ctx, _env.get_template(template).render(**ctx)
