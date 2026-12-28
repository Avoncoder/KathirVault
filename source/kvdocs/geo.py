"""Approximate latitude from the installation address, looked up online
(OpenStreetMap Nominatim, free, no key). Used automatically at Start when a
document needs GPS and the customer has none. Max one request per second
(the service's rule)."""
import json
import time
import urllib.parse
import urllib.request

from . import values as V

URL = "https://nominatim.openstreetmap.org/search"
USER_AGENT = "KathirVaultDocs/1.0"


def fetch(query: str) -> list:
    url = URL + "?" + urllib.parse.urlencode({"q": query, "format": "jsonv2", "limit": 1, "countrycodes": "in"})
    req = urllib.request.Request(url, headers={"User-Agent": USER_AGENT, "Accept-Language": "en"})
    with urllib.request.urlopen(req, timeout=20) as r:
        return json.load(r)


class Geocoder:
    PAUSE = 1.1

    def __init__(self, fetch_fn=None, pause=None):
        self.fetch = fetch_fn or (lambda q: fetch(q))
        self.pause = self.PAUSE if pause is None else pause
        self._last = 0.0

    def search(self, query):
        wait = self.pause - (time.monotonic() - self._last)
        if wait > 0:
            time.sleep(wait)
        try:
            return self.fetch(query)
        finally:
            self._last = time.monotonic()


def queries(address: str, state_label: str) -> list:
    """Full address first, then dropping the first part each time (house no, street ...)."""
    parts = [p.strip() for p in address.split(",") if p.strip()]
    return [", ".join(parts[i:] + [state_label, "India"]) for i in range(len(parts))]


def find_latitude(address: str, state, geocoder) -> tuple:
    """-> (latitude text, note). Raises V.Unclear if nothing inside the state is found."""
    if not address:
        raise V.Unclear("no address to look up GPS")
    lo, hi = state.latitude_range or (-90, 90)
    try:
        for q in queries(address, state.label):
            for hit in geocoder.search(q) or []:
                lat = float(hit["lat"])
                if lo <= lat <= hi:
                    return V.fmt_latitude(lat), f"approximate, found online for '{q}'"
    except OSError as e:
        raise V.Unclear(f"GPS lookup failed (internet?): {e}")
    raise V.Unclear("GPS not found online for the address")
