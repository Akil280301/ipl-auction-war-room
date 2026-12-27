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
EXTRA = ["pp_bat_runs", "pp_bat_balls", "death_bat_runs", "bowl_balls", "dots", "pp_runs", "pp_balls", "death_runs", "death_balls"]   # raw counts (newer build_stats.py)
VENUE_STATS = "data/player_venue_stats.csv"
VENUE_PROFILE = "data/venue_profile.csv"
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
    raw = all(c in df.columns for c in EXTRA)
    for c in EXTRA:
        if c not in df: df[c] = 0
    for c in SUM + EXTRA: df[c] = pd.to_numeric(df[c], errors="coerce").fillna(0)
    SUMX = SUM + EXTRA
    if "team" not in df: df["team"] = ""
    df["team"] = df["team"].fillna("").astype(str)
    total = df.groupby(["player_id", "player"], as_index=False)[SUMX].sum()
    comps, teams, seasons = {}, {}, {}
    for (pid, comp), g in df.groupby(["player_id", "comp"]):
        comps.setdefault(pid, {})[comp] = g[SUMX].sum()
    for pid, g in df.groupby("player_id"):
        teams[pid] = {t for t in g["team"] if t}
        seasons[pid] = sorted(set(g["season"].astype(str)))
    tseason = {}
    for pid, team, season, comp in df[["player_id", "team", "season", "comp"]].itertuples(index=False):
        if team: tseason.setdefault(pid, []).append((team, int(re.match(r"\d{4}", str(season)).group()) if re.match(r"\d{4}", str(season)) else 0, comp))
    idx = {r["player_id"]: dict(name=r["player"], tot=r, comps=comps.get(r["player_id"], {}),
                                teams=teams.get(r["player_id"], set()), seasons=seasons.get(r["player_id"], []), tseason=tseason.get(r["player_id"], []))
           for _, r in total.iterrows()}
    by_key, by_name, sur = {}, {}, {}
    for pid, d in idx.items():
        k = _key(d["name"]); by_key.setdefault(k, []).append(pid); sur[k[1]] = sur.get(k[1], 0) + 1
        by_name[" ".join(_norm(d["name"]))] = pid
    ov = {}
    if os.path.exists(OVERRIDES):
        for _, r in pd.read_csv(OVERRIDES).iterrows():
            ov[" ".join(_norm(r["pool_name"]))] = " ".join(_norm(r["cricsheet_name"]))
    S = dict(idx=idx, by_key=by_key, by_name=by_name, ov=ov, sur=sur, names=list(by_name), raw=raw, bm=_benchmarks(total) if raw else {}, ven={}, vprof={})
    if os.path.exists(VENUE_STATS) and os.path.exists(VENUE_PROFILE):
        vp = pd.read_csv(VENUE_PROFILE); S["vprof"] = {r["venue"]: r["pitch"] for _, r in vp.iterrows()}
        vs = pd.read_csv(VENUE_STATS)
        for pid, g in vs.groupby("player_id"): S["ven"][pid] = g.to_dict("records")
    return S


# ---------------------------------------------------------------- skills & pitches (the 'dossier' on one player)
def _benchmarks(total):
    """Sorted arrays of every player's rate, so a number can be turned into 'top x% of players'."""
    t = total; bm = {}
    b = t[t.bat_balls >= 100]
    bm["pp_sr"] = np.sort((b[b.pp_bat_balls >= 40].pp_bat_runs / b[b.pp_bat_balls >= 40].pp_bat_balls * 100).values)
    bm["death_sr"] = np.sort((b[b.death_bat_balls >= 30].death_bat_runs / b[b.death_bat_balls >= 30].death_bat_balls * 100).values)
    bm["six"] = np.sort((b.sixes / b.bat_balls * 100).values)
    bm["sr"] = np.sort((b.bat_runs / b.bat_balls * 100).values)
    w = t[t.bowl_balls >= 60]
    bm["econ"] = np.sort((w.bowl_runs / w.bowl_balls * 6).values)
    bm["dot"] = np.sort((w.dots / w.bowl_balls * 100).values)
    bm["w4"] = np.sort((w.wkts / (w.bowl_balls / 6) * 4).values)
    q = w[w.pp_balls >= 24]; bm["pp_econ"] = np.sort((q.pp_runs / q.pp_balls * 6).values)
    d = w[w.death_balls >= 24]; bm["death_econ"] = np.sort((d.death_runs / d.death_balls * 6).values)
    return bm


def _top(arr, x, lower_is_better=False):
    """Share of players this player beats (0..1)."""
    if len(arr) < 20: return None
    r = float(np.searchsorted(arr, x, side="right")) / len(arr)
    return 1 - r if lower_is_better else r


def skills(S, pid):
    """-> [(tone, text)]: what he is good at / weak at, from ball-by-ball splits vs all players in the data. Needs the newer build_stats.py."""
    if not S or pid is None: return []
    if not S.get("raw"): return [("warn", "Skill splits need the newer data: re-run  python scripts/build_stats.py  once.")]
    t = S["idx"][pid]["tot"]; bm = S["bm"]; out = []

    def add(p, good_txt, bad_txt, detail):
        if p is None: return
        if p >= 0.75: out.append((p, "good", f"{good_txt} - {detail} (better than {p:.0%} of players)"))
        elif p <= 0.25: out.append((1 - p, "warn", f"{bad_txt} - {detail} (only better than {p:.0%})"))
    if t["bat_balls"] >= 100:
        if t["pp_bat_balls"] >= 40:
            sr = t["pp_bat_runs"] / t["pp_bat_balls"] * 100; add(_top(bm["pp_sr"], sr), "Powerplay hitter", "Slow in the powerplay", f"SR {sr:.0f} in {int(t['pp_bat_balls'])} balls")
        if t["death_bat_balls"] >= 30:
            sr = t["death_bat_runs"] / t["death_bat_balls"] * 100; add(_top(bm["death_sr"], sr), "Death-overs finisher", "Struggles to finish", f"SR {sr:.0f} in {int(t['death_bat_balls'])} balls")
        six = t["sixes"] / t["bat_balls"] * 100; add(_top(bm["six"], six), "Big hitter", "Few sixes", f"{six:.1f} sixes per 100 balls")
    if t["bowl_balls"] >= 60:
        e = t["bowl_runs"] / t["bowl_balls"] * 6; add(_top(bm["econ"], e, True), "Economical bowler", "Expensive bowler", f"economy {e:.1f} over {t['bowl_balls'] / 6:.0f} overs")
        w4 = t["wkts"] / (t["bowl_balls"] / 6) * 4; add(_top(bm["w4"], w4), "Wicket-taker", "Few wickets", f"{w4:.1f} wkts per 4 overs")
        dt = t["dots"] / t["bowl_balls"] * 100; add(_top(bm["dot"], dt), "Dot-ball bowler", "Gives away singles easily", f"{dt:.0f}% dot balls")
        if t["pp_balls"] >= 24:
            pe = t["pp_runs"] / t["pp_balls"] * 6; add(_top(bm["pp_econ"], pe, True), "Powerplay bowler", "Costly in the powerplay", f"economy {pe:.1f} in {int(t['pp_balls'])} balls")
        if t["death_balls"] >= 24:
            de = t["death_runs"] / t["death_balls"] * 6; add(_top(bm["death_econ"], de, True), "Death-overs bowler", "Leaks runs at the death", f"economy {de:.1f} in {int(t['death_balls'])} balls")
    out.sort(key=lambda x: -x[0])
    good = [(k, s) for _, k, s in out if k == "good"][:4]; bad = [(k, s) for _, k, s in out if k == "warn"][:2]
    return good + bad


def pitch_lines(S, pid):
    """-> [(tone, text)] how he performs on high-scoring vs low-scoring/slow grounds (2024+ T20 data in the files you built)."""
    if not S or pid is None: return []
    if not S.get("ven"): return [("warn", "Pitch records need the newer data: re-run  python scripts/build_stats.py  once.")]
    rows = S["ven"].get(pid, []); tiers = {}
    for r in rows:
        k = S["vprof"].get(r["venue"], "unrated (few matches)")
        a = tiers.setdefault(k, dict(runs=0, balls=0, outs=0, bruns=0, bballs=0, wk=0, m=0))
        a["runs"] += r["bat_runs"]; a["balls"] += r["bat_balls"]; a["outs"] += r["outs"]; a["bruns"] += r["bowl_runs"]; a["bballs"] += r["bowl_balls"]; a["wk"] += r["wkts"]; a["m"] += r["matches"]
    out = []
    hi, lo = tiers.get("high-scoring"), tiers.get("low-scoring / slow")

    def bat(a): return a["runs"] / a["balls"] * 100 if a and a["balls"] >= 40 else None

    def bowl(a): return a["bruns"] / a["bballs"] * 6 if a and a["bballs"] >= 36 else None
    sh, sl = bat(hi), bat(lo)
    if sh and sl:
        out.append(("good" if sh - sl >= 15 else "warn" if sl - sh >= 15 else "info", f"Batting: SR {sh:.0f} on high-scoring grounds vs {sl:.0f} on low-scoring/slow ones" +
                    (" - thrives on true, fast pitches." if sh - sl >= 15 else " - copes better than most on slow, turning pitches." if sl - sh >= 15 else " - steady across pitch types.")))
    elif sh or sl: out.append(("info", f"Batting SR {sh or sl:.0f} on {'high-scoring' if sh else 'low-scoring / slow'} grounds (too little on the other type to compare)."))
    eh, el = bowl(hi), bowl(lo)
    if eh and el:
        out.append(("good" if eh - el >= 1.0 else "warn" if el - eh >= 1.0 else "info", f"Bowling: economy {eh:.1f} on high-scoring grounds vs {el:.1f} on low-scoring/slow ones" +
                    (" - holds his line even on flat pitches." if el - eh >= 1.0 else " - better on helpful pitches (slow/low-scoring)." if eh - el >= 1.0 else " - steady across pitch types.")))
    elif eh or el: out.append(("info", f"Bowling economy {eh or el:.1f} on {'high-scoring' if eh else 'low-scoring / slow'} grounds (too little on the other type to compare)."))
    return out


def ground_record(S, pid, pattern):
    """His record at venues whose name matches `pattern` (regex, case-insensitive), e.g. a franchise's home ground. -> (text|None)."""
    if not S or pid is None or not pattern: return None
    rx = re.compile(pattern, re.I); a = dict(m=0, runs=0, balls=0, outs=0, bruns=0, bballs=0, wk=0)
    for r in S.get("ven", {}).get(pid, []):
        if rx.search(r["venue"]):
            a["m"] += r["matches"]; a["runs"] += r["bat_runs"]; a["balls"] += r["bat_balls"]; a["outs"] += r["outs"]; a["bruns"] += r["bowl_runs"]; a["bballs"] += r["bowl_balls"]; a["wk"] += r["wkts"]
    if a["m"] == 0: return None
    bits = []
    if a["balls"] >= 20: bits.append(f"{a['runs']} runs at SR {a['runs'] / a['balls'] * 100:.0f}" + (f", avg {a['runs'] / a['outs']:.0f}" if a["outs"] else ""))
    if a["bballs"] >= 12: bits.append(f"{a['wk']} wkts, economy {a['bruns'] / a['bballs'] * 6:.1f}")
    return f"{a['m']} match(es) there since 2024: " + ("; ".join(bits) if bits else "too little to judge")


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
        import talent
        tl = talent.estimate(S, pid, p["role"]) if S else dict(adj=0, lines=[])
        p["talent"] = tl
        p["rating"] = int(_clamp(p["rating_base"] + (pr["form"] or 0) + tl["adj"], 0, 100))
        review.append(dict(pool_name=p["name"], country=p["country"], matched=pr.get("cs_name", ""), how=how, matches=pr["t20_m"]))
    if write_review and review:
        try: pd.DataFrame(review).to_csv(REVIEW, index=False)
        except OSError: pass
    return players
