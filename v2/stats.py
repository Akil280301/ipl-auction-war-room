"""Recent T20 form + player profiles from Cricsheet-derived data/player_season_stats.csv.
Used at runtime. If the CSV is missing the app still works (no stats, ratings unchanged).
Optional: data/name_overrides.csv (pool_name,cricsheet_name) for manual name fixes."""
import difflib, os, re, unicodedata
import numpy as np
import pandas as pd

STATS = "data/player_season_stats.csv"
OVERRIDES = "data/name_overrides.csv"
REVIEW = "data/stats_match_review.csv"
SUM = ["matches", "bat_runs", "bat_balls", "outs", "fours", "sixes", "bowl_runs", "wkts",
       "death_bat_balls", "overs_bowled"]
COMMON_SURNAME = 5
FORM_MIN, FORM_MAX = -4, 8
TEAM_KEY = {"CSK": "chennai", "DC": "delhi", "GT": "gujarat", "KKR": "kolkata", "LSG": "lucknow", "MI": "mumbai",
            "PBKS": "punjab", "RCB": "royal challengers", "RR": "rajasthan", "SRH": "sunrisers"}
ROLE_ONEHOT = {"BAT": 0, "WK": 1, "AR": 2, "BOWL": 3}
# (mean, sd) priors used to standardise style features: sr, balls/match, six%, death share, econ, wkts/4ov, overs/match
PRIORS = [(135, 25), (10, 6), (4, 3), (.15, .1), (8.6, 1.1), (1.2, .8), (2.0, 1.2)]
FEATURE_NAMES = ["strike rate", "balls faced per match", "six rate", "death-over batting share", "economy", "wickets per 4 overs", "overs per match"]


def mtime(path=STATS):
    try: return os.stat(path).st_mtime_ns
    except OSError: return 0


def _norm(s):
    s = unicodedata.normalize("NFKD", str(s)).encode("ascii", "ignore").decode().lower()
    return re.sub(r"[^a-z ]", " ", s).split()


def _key(name):
    t = _norm(name)
    return (t[0][0], t[-1]) if t else ("", "")


def _clamp(x, lo, hi): return max(lo, min(hi, x))


def load(_stamp=None):
    """-> index dict or {} if no stats file."""
    if not os.path.exists(STATS): return {}
    df = pd.read_csv(STATS)
    if df.empty: return {}
    for c in SUM: df[c] = pd.to_numeric(df[c], errors="coerce").fillna(0)
    if "team" not in df: df["team"] = ""
    df["team"] = df["team"].fillna("").astype(str)
    total = df.groupby(["player_id", "player"], as_index=False)[SUM].sum()
    comps, teams, seasons = {}, {}, {}
    for (pid, comp), g in df.groupby(["player_id", "comp"]):
        comps.setdefault(pid, {})[comp] = g[SUM].sum()
    for pid, g in df.groupby("player_id"):
        teams[pid] = {t for t in g["team"] if t}
        seasons[pid] = sorted(set(g["season"].astype(str)))
    idx = {r["player_id"]: dict(name=r["player"], tot=r, comps=comps.get(r["player_id"], {}),
                                teams=teams.get(r["player_id"], set()), seasons=seasons.get(r["player_id"], []))
           for _, r in total.iterrows()}
    by_key, by_name, sur = {}, {}, {}
    for pid, d in idx.items():
        k = _key(d["name"]); by_key.setdefault(k, []).append(pid); sur[k[1]] = sur.get(k[1], 0) + 1
        by_name[" ".join(_norm(d["name"]))] = pid
    ov = {}
    if os.path.exists(OVERRIDES):
        for _, r in pd.read_csv(OVERRIDES).iterrows():
            ov[" ".join(_norm(r["pool_name"]))] = " ".join(_norm(r["cricsheet_name"]))
    return dict(idx=idx, by_key=by_key, by_name=by_name, ov=ov, sur=sur, names=list(by_name))


def _team_ok(cand_teams, hints):
    return any(h in t.lower() for t in cand_teams for h in hints)


def match(name, S, hints=()):
    """-> (pid|None, how). hints = lowercase team/country words (e.g. 'chennai', 'india') to disambiguate."""
    full = " ".join(_norm(name))
    if full in S["ov"]:
        pid = S["by_name"].get(S["ov"][full]); return (pid, "override") if pid else (None, "override name not in stats")
    if full in S["by_name"]: return S["by_name"][full], "exact"
    c = S["by_key"].get(_key(name), [])
    hints = [h.lower() for h in hints if h]
    if len(c) > 1 and hints:
        ch = [p for p in c if _team_ok(S["idx"][p]["teams"], hints)]
        if len(ch) == 1: return ch[0], "initial+surname+team"
        if len(ch) > 1: c = ch
    elif len(c) == 1 and hints and S["sur"].get(_key(name)[1], 0) >= COMMON_SURNAME:
        if _team_ok(S["idx"][c[0]]["teams"], hints): return c[0], "initial+surname+team"
    if len(c) == 1:
        if S["sur"].get(_key(name)[1], 0) >= COMMON_SURNAME:
            return None, "common surname - add to name_overrides.csv: " + S["idx"][c[0]]["name"]
        return c[0], "initial+surname"
    if len(c) > 1:
        best = sorted(c, key=lambda p: -S["idx"][p]["tot"]["matches"])
        sc = [difflib.SequenceMatcher(None, full, " ".join(_norm(S["idx"][p]["name"]))).ratio() for p in best]
        top = max(sc)
        if sorted(sc)[-1] - (sorted(sc)[-2] if len(sc) > 1 else 0) > 0.15 and top > 0.6:
            return best[sc.index(top)], "initial+surname (best name sim)"
        return None, "ambiguous: " + "; ".join(S["idx"][p]["name"] for p in best[:4])
    m = difflib.get_close_matches(full, S["names"], n=1, cutoff=0.9)
    return (S["by_name"][m[0]], "fuzzy") if m else (None, "no match")


def _line(S, pid):
    parts = []
    for comp, r in S["idx"][pid]["comps"].items():
        bits = []
        if r["bat_balls"] >= 30: bits.append(f"{int(r['bat_runs'])} runs SR {r['bat_runs'] / r['bat_balls'] * 100:.0f}")
        if r["overs_bowled"] >= 5: bits.append(f"{int(r['wkts'])} wkts econ {r['bowl_runs'] / r['overs_bowled']:.1f}")
        if bits: parts.append(f"{comp.upper()} {int(r['matches'])}m: " + ", ".join(bits))
    return " | ".join(parts)


def form(t, role):
    bat = bowl = 0.0
    if t["bat_balls"] >= 40:
        sr = t["bat_runs"] / t["bat_balls"] * 100
        bat = _clamp((sr - 135) / 6, -3, 6) * min(1, t["bat_balls"] / 250)
    ov = t["overs_bowled"]
    if ov >= 8:
        econ, w4 = t["bowl_runs"] / ov, t["wkts"] / ov * 4
        bowl = (_clamp((8.6 - econ) * 2, -3, 4) + _clamp((w4 - 1.0) * 3, -1, 4)) * min(1, ov / 30)
    v = bat if role in ("BAT", "WK") else bowl if role == "BOWL" else bat + bowl
    return int(round(_clamp(v, FORM_MIN, FORM_MAX)))


def vector(t, role):
    """Style vector: role one-hot (x1.5) + 7 standardised features (missing -> 0 = average)."""
    v = np.zeros(11)
    v[ROLE_ONEHOT.get(role, 0)] = 1.5
    m = max(t["matches"], 1) if t is not None else 1
    if t is not None:
        raw = [t["bat_runs"] / t["bat_balls"] * 100 if t["bat_balls"] >= 40 else None,
               t["bat_balls"] / m if t["bat_balls"] >= 40 else None,
               t["sixes"] / t["bat_balls"] * 100 if t["bat_balls"] >= 40 else None,
               t["death_bat_balls"] / t["bat_balls"] if t["bat_balls"] >= 40 else None,
               t["bowl_runs"] / t["overs_bowled"] if t["overs_bowled"] >= 8 else None,
               t["wkts"] / t["overs_bowled"] * 4 if t["overs_bowled"] >= 8 else None,
               t["overs_bowled"] / m if t["overs_bowled"] >= 8 else None]
        for i, (x, (mu, sd)) in enumerate(zip(raw, PRIORS)):
            if x is not None: v[4 + i] = _clamp((x - mu) / sd, -2.5, 2.5)
    return v


def profile(S, pid, role):
    """Everything the advisor needs about one player's recent record."""
    if not S or pid is None:
        return dict(pid=None, ipl_m=0, t20_m=0, dom_m=0, form=None, line="", vec=vector(None, role), has=False, comps=[])
    d = S["idx"][pid]; t = d["tot"]
    ipl = d["comps"].get("ipl"); smat = d["comps"].get("smat")
    return dict(pid=pid, ipl_m=int(ipl["matches"]) if ipl is not None else 0, t20_m=int(t["matches"]),
                dom_m=int(smat["matches"]) if smat is not None else 0, form=form(t, role), line=_line(S, pid),
                vec=vector(t, role), has=True, comps=sorted(d["comps"]), cs_name=d["name"])


def enrich(players, S, write_review=False):
    """Adds profile fields to each pool player dict and adjusts rating by recent form (rating_base kept)."""
    review = []
    for p in players:
        p.setdefault("rating_base", p["rating"])
        hints = [TEAM_KEY.get(p.get("ipl_team") or "", "")] + ([p["country"]] if p.get("overseas") else [])
        pid, how = match(p["name"], S, hints) if S else (None, "no stats file")
        pr = profile(S, pid, p["role"])
        p.update(stat_match=how, stat_line=pr["line"], form=pr["form"], ipl_m=pr["ipl_m"], t20_m=pr["t20_m"], dom_m=pr["dom_m"],
                 vec=pr["vec"], has_stats=pr["has"], pid=pid)
        p["rating"] = int(_clamp(p["rating_base"] + (pr["form"] or 0), 0, 100))
        review.append(dict(pool_name=p["name"], country=p["country"], matched=pr.get("cs_name", ""), how=how, matches=pr["t20_m"]))
    if write_review and review:
        try: pd.DataFrame(review).to_csv(REVIEW, index=False)
        except OSError: pass
    return players
