"""Best-effort sync from iplt20.com. The player table is rendered client-side, so pool sync may fail -> use CSV."""
import re, json, requests, pandas as pd
from bs4 import BeautifulSoup
H = {"User-Agent": "Mozilla/5.0"}
CODES = {"Chennai Super Kings":"CSK","Delhi Capitals":"DC","Gujarat Titans":"GT","Kolkata Knight Riders":"KKR",
         "Lucknow Super Giants":"LSG","Mumbai Indians":"MI","Punjab Kings":"PBKS","Rajasthan Royals":"RR",
         "Royal Challengers Bengaluru":"RCB","Sunrisers Hyderabad":"SRH"}

def fetch_team_rows(url="https://www.iplt20.com/auction/2027"):
    """Returns [(code,name,purse_lakh,squad,overseas)] parsed from the 'Team Purses' block."""
    text = BeautifulSoup(requests.get(url, headers=H, timeout=20).text, "html.parser").get_text(" ", strip=True)
    rows = []
    for name, code in CODES.items():
        m = re.search(re.escape(name) + r"\s*₹\s*([\d.]+)\s*Cr\s*(\d+)\s*players\D+?(\d+)\s*overseas", text)
        if m: rows.append((code, name, int(round(float(m[1]) * 100)), int(m[2]), int(m[3])))
    if len(rows) != 10: raise RuntimeError(f"Parsed {len(rows)}/10 teams - page layout may have changed.")
    return rows

def to_cr(v):
    """Base price -> crore, whether the feed gives rupees, lakh or crore."""
    try: v = float(str(v).replace(",", ""))
    except ValueError: return 0.3
    return v / 1e7 if v >= 1e5 else v / 100 if v > 50 else v or 0.3

def fetch_pool(url="https://www.iplt20.com/auction/2027/to-be-auctioned", json_url=None):
    """Tries (1) a JSON endpoint you found in browser DevTools > Network, (2) the page's __NEXT_DATA__ blob."""
    if json_url: data = requests.get(json_url, headers=H, timeout=20).json()
    else:
        tag = BeautifulSoup(requests.get(url, headers=H, timeout=20).text, "html.parser").find("script", id="__NEXT_DATA__")
        if not tag: raise RuntimeError("No embedded data - the table is loaded by JS. Use json_url or a CSV.")
        data = json.loads(tag.string)
    def walk(o):
        if isinstance(o, list) and o and isinstance(o[0], dict) and any("base" in k.lower() for k in o[0]): yield o
        for v in (o.values() if isinstance(o, dict) else o if isinstance(o, list) else []): yield from walk(v)
    for lst in walk(data):
        g = lambda d, *ks: next((d[k] for kk in ks for k in d if kk in k.lower()), None)
        rows = [dict(name=g(d,"name"), country=g(d,"country","nation") or "India", role=g(d,"role","speciality") or "BAT",
                     base_cr=to_cr(g(d,"base")), set=g(d,"set") or "") for d in lst]
        if rows: return pd.DataFrame(rows)
    raise RuntimeError("Couldn't find a player list in the response.")
