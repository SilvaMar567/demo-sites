"""Renders the template with a made-up business so the design can be reviewed."""
import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).parent))
from site_builder import render

SAMPLE_PLACE = {
    "id": "SAMPLE",
    "displayName": {"text": "Polar Line Snow Services"},
    "formattedAddress": "Barrhaven, Ottawa, ON",
    "location": {"latitude": 45.2745, "longitude": -75.7401},
    "nationalPhoneNumber": "(613) 555-0142",
    "internationalPhoneNumber": "+1 613-555-0142",
    "rating": 4.8, "userRatingCount": 37,
    "googleMapsUri": "https://maps.google.com/",
    "regularOpeningHours": {"periods": [
        {"open": {"day": d, "hour": 6, "minute": 0}, "close": {"day": d, "hour": 20, "minute": 0}} for d in range(1, 6)
    ] + [{"open": {"day": 6, "hour": 7, "minute": 0}, "close": {"day": 6, "hour": 17, "minute": 0}}]},
}
SAMPLE_DATA = {"reviews": [
    {"rating": 5, "author": "Sample reviewer A", "when": "2 weeks ago", "text": "Driveway was clear before 7 am after the big storm, and they came back for the city snowbank."},
    {"rating": 5, "author": "Sample reviewer B", "when": "a month ago", "text": "Easy to set up a seasonal contract by text. Friendly crew."},
    {"rating": 4, "author": "Sample reviewer C", "when": "2 months ago", "text": "Reliable all last winter. Salted our steps without being asked."},
    {"rating": 5, "author": "Sample reviewer D", "when": "3 months ago", "text": "They plow our small office lot before staff arrive. Never had to call twice."},
    {"rating": 5, "author": "Sample reviewer E", "when": "a year ago", "text": "Fair price for the season and they always text when they're on the way."}
]}

if __name__ == "__main__":
    out = Path(sys.argv[1] if len(sys.argv) > 1 else "preview/index.html")
    out.parent.mkdir(parents=True, exist_ok=True)
    ctx, html = render(SAMPLE_PLACE, preview_data=SAMPLE_DATA)
    out.write_text(html, encoding="utf-8")
    print(out, ctx["slug"], ctx["area"], ctx["nearby"])
