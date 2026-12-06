"""Player photos. Looks up a Wikimedia thumbnail for a player the first time he is shown and remembers the answer in
data/player_images.csv. You can paste ANY image URL for a player into that CSV (e.g. an iplt20.com headshot) and it wins.
If a lookup fails (offline, no article) the UI shows a clean initials avatar - nothing breaks and nothing is slow twice."""
import csv, os, re
import requests

PATH = "data/player_images.csv"
UA = {"User-Agent": "IPLWarRoom/1.0 (educational mock auction dashboard)"}
_mem, _fails = None, 0


def _load():
    global _mem
    if _mem is None:
        _mem = {}
        if os.path.exists(PATH):
            with open(PATH, newline="", encoding="utf-8") as f:
                for r in csv.DictReader(f): _mem[r["name"]] = r.get("url", "")
    return _mem


def _save(name, url):
    new = not os.path.exists(PATH)
    try:
        with open(PATH, "a", newline="", encoding="utf-8") as f:
            w = csv.writer(f)
            if new: w.writerow(["name", "url"])
            w.writerow([name, url])
    except OSError: pass


def _wiki(name):
    r = requests.get("https://en.wikipedia.org/w/api.php", headers=UA, timeout=2.5, params=dict(
        action="query", format="json", generator="search", gsrsearch=f"{name} cricketer", gsrlimit=4,
        prop="pageimages|description", piprop="thumbnail", pithumbsize=300))
    pages = (r.json().get("query") or {}).get("pages") or {}
    toks = [t for t in re.sub(r"[^a-z ]", " ", name.lower()).split() if len(t) > 2]
    best = None
    for p in sorted(pages.values(), key=lambda p: p.get("index", 99)):
        title = p.get("title", "").lower()
        if "cricket" in (p.get("description") or "").lower() and toks and toks[-1] in title and p.get("thumbnail"):
            best = p["thumbnail"]["source"]; break
    return best or ""


def get(name, fetch=True):
    """URL or None. Never raises."""
    global _fails
    m = _load()
    if name in m: return m[name] or None
    if not fetch or _fails >= 2: return None
    try:
        url = _wiki(name); m[name] = url; _save(name, url); _fails = 0
        return url or None
    except Exception:
        _fails += 1          # offline / blocked: stop trying after 2 failures so the app stays fast
        return None
