"""Auction history (every past auction): import any season's CSV, remember it, and turn it into evidence for the Room.

    import_csv(df)  - detects the columns (player, team, price, season, base, role, country, sold/unsold), cleans money units and team names
    merge(old, new) - upsert by season, so uploading next year's file (or the whole file again) never duplicates rows
    player_history, comps, estimate, team_habits - what the Room page shows
The file lives in data/auction_history.csv. Nothing here is tied to the IPL; team names are mapped to codes when they look like IPL franchises.
"""
import difflib, os, re
import numpy as np, pandas as pd

PATH = os.path.join("data", "auction_history.csv")
COLS = ["season", "player", "team", "price_cr", "base_cr", "role", "country", "sold"]
SYN = dict(
    season=["season", "year", "auction_year", "auction", "edition", "ipl_year"],
    player=["player", "player_name", "name", "playername", "cricketer"],
    team=["team", "franchise", "buyer", "sold_to", "team_name", "bought_by", "final_team", "winning_team", "purchased_by", "buying_team"],
    base=["base_price", "base", "reserve_price", "reserve", "basic_price", "base_price_cr", "base_price_inr", "baseprices"],
    price=["winning_bid", "price", "sold_price", "final_price", "amount", "price_paid", "sold_for", "final_bid", "sale_price", "price_cr", "price_inr", "sold_amount", "bid"],
    role=["role", "playing_role", "category", "speciality", "specialism", "player_role", "type"],
    country=["country", "nationality", "nation", "player_country"],
    status=["status", "sold_status", "result", "sold_unsold", "sold_unsold_status", "auction_status", "outcome"],
)
TEAM_RULES = [("chennai", "CSK"), ("delhi", "DC"), ("gujarat titans", "GT"), ("gujarat lions", "GL"), ("kolkata", "KKR"), ("lucknow", "LSG"), ("mumbai", "MI"), ("punjab", "PBKS"),
              ("bangalore", "RCB"), ("bengaluru", "RCB"), ("rajasthan", "RR"), ("sunrisers", "SRH"), ("hyderabad", "SRH"), ("deccan", "DCH"), ("kochi", "KTK"), ("pune warriors", "PWI"),
              ("rising pune", "RPS"), ("pune", "RPS")]
CODES = {"CSK", "DC", "GT", "KKR", "LSG", "MI", "PBKS", "RCB", "RR", "SRH", "KXIP", "DD"}


def _h(c): return re.sub(r"[^a-z0-9]+", "_", str(c).strip().lower()).strip("_")


def detect(df):
    """-> {canonical field: source column or None}. Exact synonym first, then 'contains', in the order the synonyms are listed."""
    heads = {_h(c): c for c in df.columns}; out = {}
    for f, syns in SYN.items():
        taken = set(out.values())
        hit = next((heads[s] for s in syns if s in heads and heads[s] not in taken), None)
        if hit is None: hit = next((heads[h] for s in syns for h in heads if len(s) > 3 and s in h and heads[h] not in taken), None)
        if hit is None and f == "team": hit = next((heads[h] for h in heads if "team" in h and heads[h] not in taken), None)
        out[f] = hit
    return out


def team_code(x):
    s = str(x or "").strip(); u = s.upper()
    if u in CODES: return {"KXIP": "PBKS", "DD": "DC"}.get(u, u)
    low = s.lower()
    return next((c for k, c in TEAM_RULES if k in low), u[:5] if s else "")


def role_code(x):
    s = str(x).lower()
    return "WK" if ("wk" in s or "keep" in s) else "AR" if ("all" in s or s.strip() == "ar") else "BOWL" if ("bowl" in s or "pace" in s or "spin" in s) else "BAT"


def to_cr(series, unit="auto", usd_inr=54.0):
    """Money -> crore. Handles numbers, '₹ 2 Cr', '20 Lakh', '2,00,00,000'. unit: auto | cr | lakh | rupees | usd (usd uses the usd_inr rate)."""
    def one(v):
        if v is None or (isinstance(v, float) and np.isnan(v)): return np.nan
        s = str(v).strip().lower().replace(",", "").replace("₹", "").replace("rs.", "").replace("rs", "").replace("inr", "").strip()
        if not s or s in ("-", "nan", "none", "unsold", "n/a"): return np.nan
        m = re.match(r"^([0-9]*\.?[0-9]+)\s*(cr|crore|crores|l|lac|lacs|lakh|lakhs)?", s)
        if not m: return np.nan
        x = float(m.group(1)); u = m.group(2)
        if u in ("cr", "crore", "crores"): return x
        if u: return x / 100
        return ("raw", x)
    vals = series.map(one); raw = [v[1] for v in vals if isinstance(v, tuple)]
    if unit == "auto":
        med = float(np.median([r for r in raw if r > 0])) if any(r > 0 for r in raw) else 0
        unit = "rupees" if med > 1e5 else "lakh" if med > 60 else "cr"
    f = dict(cr=1.0, lakh=1 / 100, rupees=1 / 1e7, usd=usd_inr / 1e7)[unit]
    return vals.map(lambda v: v[1] * f if isinstance(v, tuple) else v), unit


def _clean_name(x): return " ".join(str(x).replace("\xa0", " ").split())


def _country(x, home):
    s = _clean_name(x)
    if not s or s.lower() in ("nan", "none"): return ""
    if s.lower().startswith("ind"): return home
    return "Overseas" if s.lower() in ("overseas", "foreign") else s


def import_csv(df, mapping=None, unit="auto", home="India", season=None, usd_inr=54.0):
    """Raw table -> canonical table (COLS). `season` is used when the file has no season column (e.g. the year is only in the file name).
    Raises ValueError naming what is missing."""
    mp = {**detect(df), **{k: v for k, v in (mapping or {}).items() if v is None or v in df.columns}}
    if not mp.get("season") and season is None: raise ValueError("Could not find a season column. Pick one in the mapping boxes (or name the file with its year, e.g. IPL_Auction_2024.csv).")
    miss = [f for f in ("player",) if not mp.get(f)]
    if miss or not (mp.get("price") or mp.get("status")): raise ValueError(f"Could not find columns for: {', '.join(miss or ['price'])}. Pick them in the mapping boxes.")
    out = pd.DataFrame({"player": df[mp["player"]].map(_clean_name)})
    out["season"] = pd.to_numeric(df[mp["season"]].astype(str).str.extract(r"(\d{4})")[0], errors="coerce") if mp.get("season") else season
    if unit == "auto" and mp.get("price") and re.search(r"\$|usd|dollar", str(mp["price"]).lower()): unit = "usd"
    price, used = to_cr(df[mp["price"]], unit, usd_inr) if mp.get("price") else (pd.Series(np.nan, index=df.index), unit)
    out["price_cr"] = price; out["base_cr"] = to_cr(df[mp["base"]], used, usd_inr)[0] if mp.get("base") else np.nan
    out["team"] = df[mp["team"]].map(team_code) if mp.get("team") else ""
    out["role"] = df[mp["role"]].map(role_code) if mp.get("role") else ""
    out["country"] = df[mp["country"]].map(lambda v: _country(v, home)) if mp.get("country") else ""
    sold = out["price_cr"].fillna(0) > 0
    if mp.get("status"):
        st = df[mp["status"]].astype(str).str.lower(); sold = sold & ~st.str.contains("unsold|not sold|withdrawn|retained_unsold")
    out["sold"] = sold
    out = out.dropna(subset=["season"]).query("player != ''"); out["season"] = out["season"].astype(int)
    out.attrs["unit"] = used; out.attrs["mapping"] = mp
    return out[COLS]


def year_in_name(name):
    m = re.findall(r"(?<!\d)(20\d{2})(?!\d)", str(name)); return int(m[-1]) if m else None


# Nationality typos seen in the Kaggle files (2025 file marks these Indian players "Overseas").
INDIAN_FIX = {"mukeshkumar", "arshdeepsingh", "saikishore", "namandhir", "swapnilsingh"}


def fill_country(H, home="India"):
    """Old seasons have no nationality column (and 2025-26 no role). Copy them from the same player's other seasons; fix known typos; leave the rest unknown ('')."""
    if not len(H): return H
    H = H.copy(); k = H["player"].map(_key)
    H.loc[k.isin(INDIAN_FIX), "country"] = home
    known = H[H["country"] != ""].assign(k=k).groupby("k")["country"].agg(lambda x: x.value_counts().index[0])
    miss = H["country"] == ""; H.loc[miss, "country"] = k[miss].map(known).fillna("")
    # the 2025/2026 files have no role column either: copy the player's role from another season
    kr = H[H["role"] != ""].assign(k=k).groupby("k")["role"].agg(lambda x: x.value_counts().index[0])
    miss = H["role"] == ""; H.loc[miss, "role"] = k[miss].map(kr).fillna("")
    return H


def import_files(items, mapping=None, unit="auto", home="India", usd_inr=54.0):
    """items = [(file name, DataFrame)]. Season comes from the file's season column, else from the year in its name.
    -> (combined table, per-file report)."""
    parts, rep = [], []
    for name, raw in items:
        det = detect(raw); has_s = bool((mapping or {}).get("season") or det.get("season"))
        yr = None if has_s else year_in_name(name)
        t = import_csv(raw, mapping, unit, home, season=yr, usd_inr=usd_inr); parts.append(t)
        rep.append(dict(file=name, season=f"{t['season'].min()}-{t['season'].max()}" if len(t) else "?", rows=len(t), money=t.attrs["unit"], nationality="yes" if (t["country"] != "").any() else "no", base_price="yes" if t["base_cr"].notna().any() else "no"))
    out = pd.concat(parts, ignore_index=True) if parts else pd.DataFrame(columns=COLS)
    out = fill_country(out, home); out.attrs["unit"] = ", ".join(sorted({r["money"] for r in rep})); return out, pd.DataFrame(rep)


def load(path=PATH):
    if not os.path.exists(path): return pd.DataFrame(columns=COLS)
    df = pd.read_csv(path, keep_default_na=False)
    for c in ("price_cr", "base_cr"): df[c] = pd.to_numeric(df[c], errors="coerce")
    df["sold"] = df["sold"].astype(str).str.lower().isin(["true", "1"]); return df


def merge(old, new):
    """Upsert by season: every season present in `new` replaces that season in `old`. Re-uploading the same file changes nothing."""
    keep = old[~old["season"].isin(new["season"].unique())] if len(old) else old
    out = pd.concat([keep, new], ignore_index=True).sort_values(["season", "price_cr"], ascending=[True, False]).reset_index(drop=True)
    return fill_country(out)


def save(df, path=PATH):
    os.makedirs(os.path.dirname(path), exist_ok=True); df[COLS].to_csv(path, index=False)


_ALIAS = {"christopher": "chris", "daniel": "dan", "nicolas": "nicholas", "mohd": "mohammed", "mohammad": "mohammed", "md": "mohammed", "benjamin": "ben", "patrick": "pat", "jonathan": "jonny", "dwayne": "dwayne"}


def _key(n):
    """Match key: lower-case letters only, initials dropped, common first-name variants merged (Christopher/Chris, Mohd/Mohammad)."""
    t = [w for w in re.findall(r"[a-z]+", str(n).lower()) if len(w) > 1]
    if t: t[0] = _ALIAS.get(t[0], t[0])
    return "".join(t)


def player_history(H, name):
    """Past auction rows for one player (exact normalised name, then close fuzzy match)."""
    if H is None or not len(H): return H.iloc[0:0] if H is not None else pd.DataFrame(columns=COLS)
    k = _key(name); keys = H["player"].map(_key)
    hit = H[keys == k]
    if hit.empty:
        m = difflib.get_close_matches(k, list(set(keys)), n=1, cutoff=0.92)
        hit = H[keys == m[0]] if m else hit
    return hit.sort_values("season")


def _wmedian(x, w):
    o = np.argsort(x); x, w = np.asarray(x)[o], np.asarray(w)[o]; c = np.cumsum(w) / w.sum(); return float(x[np.searchsorted(c, .5)])


def _comp_rows(H, base_cr, role, overseas, home, before=None, tol=1.5):
    S = H[H["sold"] & (H["price_cr"] > 0) & (H["base_cr"] > 0)]
    if before is not None: S = S[S["season"] < before]
    if not len(S): return S
    S = S.assign(ov=(S["country"].str.lower() != home.lower()) & (S["country"] != ""), unk=S["country"] == "")
    near = S[(np.abs(np.log(S["base_cr"] / base_cr)) <= np.log(tol)) & ((S["ov"] == overseas) | S["unk"])]
    byrole = near[near["role"] == role]
    return byrole if len(byrole) >= 6 else near


def estimate(H, base_cr, role, overseas, home="India", before=None):
    """Price anchor from comparable past sales: same base-price band, role (if enough) and overseas flag; recent seasons count more.
    Works on price / base multiples, so it needs no inflation adjustment. -> dict(price, low, high, n) or None."""
    C = _comp_rows(H, base_cr, role, overseas, home, before)
    if len(C) < 5: return None
    mult = (C["price_cr"] / C["base_cr"]).values; w = 0.85 ** (C["season"].max() - C["season"]).values
    return dict(price=_wmedian(mult, w) * base_cr, low=float(np.quantile(mult, .25)) * base_cr, high=float(np.quantile(mult, .75)) * base_cr, n=len(C))


def backtest(H, home="India"):
    """Honest check: predict every sale of the latest season using only earlier seasons. Compares the comps method with a naive 'base x median multiple'."""
    S = H[H["sold"] & (H["price_cr"] > 0) & (H["base_cr"] > 0)]
    if S["season"].nunique() < 2: return None
    last = S["season"].max(); T = S[S["season"] == last]; P = S[S["season"] < last]
    if len(T) < 15 or len(P) < 50: return None
    ov = lambda d: (d["country"].str.lower() != home.lower()) & (d["country"] != "")
    pm = (P["price_cr"] / P["base_cr"]).median(); e1, e2 = [], []
    for r, o in zip(T.itertuples(), ov(T)):
        est = estimate(P, r.base_cr, r.role, bool(o), home)
        if est: e1.append(abs(est["price"] - r.price_cr)); e2.append(abs(pm * r.base_cr - r.price_cr))
    if len(e1) < 10: return None
    return dict(season=int(last), n=len(e1), mae_comps=float(np.mean(e1)), mae_naive=float(np.mean(e2)), better=float(np.mean(e1)) < float(np.mean(e2)))


def comps_table(H, base_cr, role, overseas, home="India", n=6):
    C = _comp_rows(H, base_cr, role, overseas, home)
    if not len(C): return C
    return C.sort_values(["season", "price_cr"], ascending=[False, False]).head(n)[["season", "player", "team", "base_cr", "price_cr", "role"]]


def team_habits(H, team, role, last_n=6, home="India"):
    """How this franchise has behaved in the last `last_n` auctions for one role. -> dict or None."""
    S = H[H["sold"] & (H["price_cr"] > 0) & (H["team"] == team)]
    if not len(S): return None
    S = S[S["season"] > S["season"].max() - last_n]; R = S[S["role"] == role]
    mult = (R["price_cr"] / R["base_cr"]).replace([np.inf], np.nan).dropna()
    top = R.sort_values("price_cr", ascending=False).head(1)
    ov = S[(S["country"].str.lower() != home.lower()) & (S["country"] != "")]
    return dict(buys=len(R), total_buys=len(S), avg_price=float(R["price_cr"].mean()) if len(R) else None, avg_mult=float(mult.median()) if len(mult) else None,
                biggest=(top.iloc[0]["player"], int(top.iloc[0]["season"]), float(top.iloc[0]["price_cr"])) if len(top) else None,
                overseas_share=float(ov["price_cr"].sum() / S["price_cr"].sum()) if S["price_cr"].sum() else None)
