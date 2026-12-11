"""Decision engine for the auction room. Pure python/numpy - no Streamlit imports (so it is testable and fast).

What is (and is not) "ML" here - see METHOD below, it is shown to the user in the app too.
"""
import difflib, os, re
import numpy as np
import pandas as pd
import config, engine as E, stats, intel

PROVEN_IPL = 15          # overwritten from config rules.proven_matches at start-up
W_FIT = dict(need=.30, quality=.20, style=.12, continuity=.10, afford=.10, slot=.12, intel=.06)

METHOD = {
    "algorithms": [
        ("Role need (rule-based)", "Counts the *actual* squad (retained + traded-in + bought in this auction) per role against a balanced target scaled to the squad size you expect to finish at "
         "(22-man base: 6 BAT, 3 WK, 5 AR, 8 BOWL; teams may stop anywhere from 18 to 25). Blended with 'proven depth' (how many incumbents have 15+ IPL matches in 2024-26) and injury-prone incumbents."),
        ("Similarity score (cosine k-NN)", "Every player gets a style vector: role + strike rate, balls faced per match, six rate, death-over share, economy, "
         "wickets per 4 overs, overs per match (from Cricsheet 2024-26). Cosine similarity finds look-alikes and measures whether a buy *duplicates* an "
         "incumbent or *fills a gap*."),
        ("Fit score (weighted multi-criteria model)", "Fit = 30% role need + 20% quality + 12% style complement + 10% continuity (re-signing a proven released player) "
         "+ 10% affordability + 12% overseas-slot value + 6% franchise intel (coach link, captaincy need, home-ground lean), times an availability discount (injury / Ashes). It is an index from 0-100, NOT a probability."),
        ("Price prediction (auction theory)", "Each team's ceiling = fair value x fit tilt x market heat x scarcity, capped by its legal max bid. In a rising-bid auction the price "
         "usually stops near the SECOND-highest ceiling, so that is the predicted hammer price. Market heat updates from the sales you record."),
        ("Matchmaking (two-way)", "'Best teams for this player' ranks the 10 franchises by fit; 'Best players for my team' ranks the remaining pool by fit for your squad."),
    ],
    "not_ml": "No model is *trained*: there is no historical auction-price dataset inside the app, so nothing can honestly claim a learned probability. "
              "Everything is transparent and every number can be traced. If you add a CSV of past auction prices, a regression model can be trained on top (next step).",
}


def clamp(x, lo, hi): return max(lo, min(hi, x))


def cos(a, b):
    na, nb = np.linalg.norm(a), np.linalg.norm(b)
    return float(a @ b / (na * nb)) if na and nb else 0.0


def _n(s): return " ".join(stats._norm(s))


# ---------------------------------------------------------------- profiles (slow part: name matching) -> cached by caller
def compute_profiles(S, pool_rows, squad_rows):
    """name -> profile for pool players and squad members. Slow (fuzzy matching), so the app caches it on the stats file's mtime."""
    out = {}
    pool = stats.enrich([dict(p) for p in pool_rows], S, write_review=True)
    for p in pool:
        out[("pool", p["name"])] = {k: p[k] for k in ("rating", "rating_base", "stat_match", "stat_line", "form", "ipl_m", "t20_m", "dom_m", "vec", "has_stats", "pid")}
    for r in squad_rows:
        if r["source"] == "sale": continue
        hints = [stats.TEAM_KEY.get(r["team"], "")]
        pid, how = stats.match(r["name"], S, hints) if S else (None, "no stats file")
        pr = stats.profile(S, pid, r["role"])
        out[("squad", r["team"], r["name"])] = dict(stat_match=how, stat_line=pr["line"], form=pr["form"], ipl_m=pr["ipl_m"], t20_m=pr["t20_m"],
                                                    dom_m=pr["dom_m"], vec=pr["vec"], has_stats=pr["has"], pid=pid)
    return out


def load_released(pool_rows):
    """pool player name -> team that released him (data/released_2027.csv, fallback: pool's 2026 IPL team)."""
    rel, names = {}, {_n(p["name"]): p["name"] for p in pool_rows}
    RELEASED = config.get()['path']['released']
    if os.path.exists(RELEASED):
        for r in pd.read_csv(RELEASED).fillna("").itertuples():
            k = _n(r.name); hit = names.get(k)
            if not hit:
                m = difflib.get_close_matches(k, list(names), n=1, cutoff=0.86)
                hit = names[m[0]] if m else None
            if hit: rel[hit] = r.team
    for p in pool_rows:
        if p["name"] not in rel and p.get("ipl_team"): rel[p["name"]] = p["ipl_team"]
    return rel


# ---------------------------------------------------------------- world
class World:
    pass


def build_world(teams_list, squad_rows, pool_rows, profiles, sales):
    W = World()
    W.teams = {t["code"]: dict(t) for t in teams_list}
    W.sales = sales
    W.pool = []
    for p in pool_rows:
        p = dict(p); p.update(profiles.get(("pool", p["name"]), dict(rating_base=p["rating"], stat_line="", form=None, ipl_m=0, t20_m=0, dom_m=0,
                                                                     vec=stats.vector(None, p["role"]), has_stats=False, pid=None, stat_match="")))
        W.pool.append(p)
    W.pool_by_id = {p["id"]: p for p in W.pool}
    W.pool_by_name = {p["name"]: p for p in W.pool}
    W.released_by = load_released(pool_rows)
    W.squad = {c: [] for c in W.teams}
    for r in squad_rows:
        r = dict(r)
        if r["source"] == "sale" and r["name"] in W.pool_by_name:
            pp = W.pool_by_name[r["name"]]
            r.update({k: pp.get(k) for k in ("stat_line", "form", "ipl_m", "t20_m", "dom_m", "vec", "has_stats")})
        else:
            r.update(profiles.get(("squad", r["team"], r["name"]), dict(stat_line="", form=None, ipl_m=0, t20_m=0, dom_m=0,
                                                                         vec=stats.vector(None, r["role"]), has_stats=False)))
        W.squad.setdefault(r["team"], []).append(r)
    W.heat = market_heat(W)
    W.scale = 1.0
    W._cache = {}
    return W


def market_heat(W):
    """How hot is this room? median(price / model fair value) over sales so far, shrunk toward 1 for few sales."""
    ratios = []
    for s in W.sales:
        fv = E.fair_value(dict(base=s["base"], rating=s["rating"]))
        if fv > 0: ratios.append(s["price"] / fv)
    if not ratios: return 1.0
    n = len(ratios); h = float(np.median(ratios))
    return round(clamp(1 + (h - 1) * n / (n + 4), 0.5, 1.5), 3)


# ---------------------------------------------------------------- need / fit / price
def need_detail(W, code, role):
    t = W.teams[code]; mem = [r for r in W.squad[code] if r["role"] == role]
    have = len(mem); pt = E.proven_target(role)
    proven = sum(1 for r in mem if r["ipl_m"] >= PROVEN_IPL)
    unknown = sum(1 for r in mem if not r["has_stats"])
    proven_est = proven + 0.5 * unknown          # unmatched incumbents count as half-proven (don't punish missing data)
    frag = sum(1 for r in mem if r.get("fragile"))
    cg = E.count_gap(t, role)
    pg = clamp((pt - proven_est) / pt, 0, 1)
    fg = min(1.0, frag / 2)
    score = 0.0 if t["squad"] >= E.MAX_SQUAD else round(0.5 * cg + 0.3 * pg + 0.2 * fg, 3)
    return dict(score=score, have=have, target=E.role_target(role), proven=proven, unknown=unknown, fragile=frag, members=mem)


def squad_similarity(W, p, code):
    """(max cosine similarity, most similar incumbent) among the team's same-role incumbents that have stats."""
    best, who = None, None
    for r in W.squad[code]:
        if r["role"] == p["role"] and r["has_stats"] and p["has_stats"]:
            s = cos(p["vec"], r["vec"])
            if best is None or s > best: best, who = s, r
    return best, who


def better_count(W, p):
    key = ("better", p["id"])
    if key not in W._cache:
        W._cache[key] = sum(1 for x in W.pool if x["status"] == "pending" and x["role"] == p["role"] and x["overseas"] == p["overseas"]
                            and x["id"] != p["id"] and x["rating"] > p["rating"])
    return W._cache[key]


def team_fit(W, p, code):
    """Fit index 0-100 for player p joining team `code`, plus the components and the team's price ceiling."""
    t = W.teams[code]
    can = E.can_take(t, p) and E.safe_max(t, p["overseas"]) >= p["base"]
    nd = need_detail(W, code, p["role"])
    sim, twin = squad_similarity(W, p, code)
    fv = E.fair_value(p)
    q = clamp((p["rating"] - 35) / 55, 0, 1)
    style = 0.5 if sim is None else clamp(1 - sim, 0, 1)
    rel = W.released_by.get(p["name"])
    cont = 0.0 if rel != code else (1.0 if p["ipl_m"] >= PROVEN_IPL else 0.4)
    cap = E.safe_max(t, p["overseas"])
    afford = clamp(cap / max(fv, 1), 0, 1.2) / 1.2
    left = E.MAX_OVERSEAS - t["overseas"]
    slot = (0.0 if left <= 0 else 0.5 if left == 1 else 0.75 if left == 2 else 1.0) if p["overseas"] else (1.0 if left <= 0 else 0.8)
    iv = intel.intel_score(W, p, code)
    comp = dict(need=nd["score"], quality=q, style=style, continuity=cont, afford=afford, slot=slot, intel=iv["score"])
    vmult = E.RISK_MULT.get(p.get("inj"), 1) * E.ASHES_MULT.get(p.get("ashes"), 1)
    fit = 0.0 if not can else round(100 * sum(W_FIT[k] * comp[k] for k in W_FIT) * vmult, 1)
    # price ceiling
    tilt = 0.7 + 0.6 * fit / 100
    scarce = 1.08 if better_count(W, p) <= 2 else 1.0
    val = fv * tilt * W.heat * getattr(W, 'scale', 1.0) * scarce * vmult
    # how much of the purse will they risk on ONE player? normally half; more if the role is desperate or a captain is wanted
    frac = 0.5
    if nd["score"] >= 0.7: frac = 0.65
    if iv["cap"]["open"] and iv["cap"]["material"] >= 0.45 and p["role"] in ("BAT", "WK", "AR"): frac = max(frac, 0.75)
    if t["squad"] < E.MAX_SQUAD - 1: val = min(val, frac * t["purse"])
    ceiling = E.r5(min(max(val, p["base"]), cap)) if can else 0
    return dict(team=code, can=can, fit=fit, comp=comp, iv=iv, need=nd, sim=sim, twin=twin, ceiling=ceiling, cap=cap, fair=E.r5(fv),
                label="Strong fit" if fit >= 65 else "Good fit" if fit >= 50 else "Depth option" if fit >= 35 else "Weak fit")


def all_fits(W, p):
    key = ("fits", p["id"], p["status"])
    if key not in W._cache: W._cache[key] = {c: team_fit(W, p, c) for c in W.teams}
    return W._cache[key]


def predict(W, p):
    """Likely buyer + predicted hammer price (~ second-highest ceiling) + each team's contention share."""
    fits = all_fits(W, p)
    live = sorted([f for f in fits.values() if f["can"] and f["ceiling"] >= p["base"]], key=lambda f: (-f["ceiling"], -f["fit"]))
    if not live: return dict(buyer=None, hammer=None, live=[], share={}, unsold_risk=True)
    top = live[0]
    hammer = E.r5(min(top["ceiling"], max(p["base"], live[1]["ceiling"] + E.TICK))) if len(live) > 1 else p["base"]
    wts = {f["team"]: max(f["fit"], 1) ** 2 * (f["ceiling"] / max(top["ceiling"], 1)) for f in live}
    tot = sum(wts.values())
    return dict(buyer=top["team"], hammer=hammer, live=live, share={k: v / tot for k, v in wts.items()}, unsold_risk=False)


def bid_plan(W, p, me, priority=()):
    f = all_fits(W, p)[me]
    if not f["can"]: return None
    target = f["ceiling"]
    rb = next((r for r in budget_plan(W, me, priority)["rows"] if r["role"] == p["role"]), None)
    return dict(open=E.r5(max(p["base"], target * 0.5)), target=target, walk=E.r5(min(f["cap"], target * 1.15)), cap=f["cap"], fit=f,
                role_budget=rb["per_player"] if rb and rb["slots"] else None, role_budget_total=rb["budget"] if rb else None)


def budget_plan(W, code, priority=()):
    """Role-aware split of the purse, instead of purse / slots.
    1. every slot you still intend to fill costs at least the minimum base (the floor);
    2. the rest ('free money') is shared by role in proportion to  slots x price-of-a-good-player x urgency,
       where urgency = how badly the squad needs that role (0..1+) and priority roles you tick get x1.6;
    3. a captain hunt (captaincy 'open') adds x1.15 to the batting-side roles.
    Slots by role = shortfall to the role target, scaled down if you will not reach it; leftover slots are 'depth'."""
    t = W.teams[code]; size = max(E.TARGET_SIZE, t["squad"], E.MIN_SQUAD)
    adds = max(0, size - t["squad"]); floor = E.MIN_BASE * adds; free = max(0, t["purse"] - floor)
    short = {r: max(0, E.role_target(r) - need_detail(W, code, r)["have"]) for r in E.ROLES}
    tot = sum(short.values()); slots = dict(short)
    if tot > adds:                                              # cannot fill every gap: keep the neediest gaps (largest-remainder scaling)
        raw = {r: short[r] * adds / tot for r in E.ROLES}; slots = {r: int(raw[r]) for r in E.ROLES}
        for r in sorted(E.ROLES, key=lambda r: raw[r] - slots[r], reverse=True)[:adds - sum(slots.values())]: slots[r] += 1
    flex = max(0, adds - sum(slots.values()))
    capopen = str(intel.data()["caps"].get(code, {}).get("status", "")).lower() == "open"
    rows, wts = [], {}
    for r in E.ROLES:
        nd = need_detail(W, code, r)
        pool = sorted([x for x in W.pool if x["status"] == "pending" and x["role"] == r and E.can_take(t, x)], key=lambda x: -x["rating"])
        top = pool[:max(1, slots[r])]
        unit = float(np.mean([E.fair_value(x) for x in top])) if top else E.MIN_BASE
        mult = (1 + nd["score"]) * (1.6 if r in priority else 1.0) * (1.15 if capopen and r in ("BAT", "WK", "AR") else 1.0)
        wts[r] = slots[r] * unit * mult
        rows.append(dict(role=r, have=nd["have"], target=nd["target"], slots=slots[r], urgency=nd["score"], priority=r in priority, unit=unit))
    wts["_flex"] = flex * E.MIN_BASE * 2.5
    W_sum = sum(wts.values()) or 1
    for row in rows:
        row["budget"] = int(round(row["slots"] * E.MIN_BASE + free * wts[row["role"]] / W_sum))
        row["per_player"] = int(round(row["budget"] / row["slots"])) if row["slots"] else 0
    flex_b = int(round(flex * E.MIN_BASE + free * wts["_flex"] / W_sum))
    return dict(rows=rows, flex=flex, flex_budget=flex_b, free=free, floor=floor, adds=adds, must=max(0, E.MIN_SQUAD - t["squad"]), capopen=capopen, size=size)


# ---------------------------------------------------------------- explanations
def explain(W, p, code):
    f = all_fits(W, p)[code]; nd = f["need"]; why, warn = [], []
    r = p["role"]
    if nd["have"] < nd["target"]:
        why.append(f"Role gap: {code} has {nd['have']} {r} vs a target of {nd['target']} ({nd['score']:.0%} need).")
    elif nd["score"] >= 0.25:
        why.append(f"Quality gap: {code} has enough {r}s ({nd['have']}) but only {nd['proven']} proven (15+ IPL games in 2024-26).")
    else:
        why.append(f"{code} is already well stocked at {r} ({nd['have']}, {nd['proven']} proven) - this would be depth/luxury.")
    frag = [x["name"] for x in nd["members"] if x.get("fragile")]
    if frag: why.append(f"Injury cover for {', '.join(frag[:2])} (marked injury-prone).")
    if f["sim"] is not None:
        if f["sim"] >= 0.8: why.append(f"Duplicates {f['twin']['name']} ({f['sim']:.0%} similar style) - limited new value.")
        elif f["sim"] <= 0.45: why.append(f"Adds a different profile from the current {r}s (closest: {f['twin']['name']}, {f['sim']:.0%} similar).")
    if W.released_by.get(p["name"]) == code:
        why.append(f"Continuity: released by {code}; {p['ipl_m']} IPL games in 2024-26" + (" - proven core." if p["ipl_m"] >= PROVEN_IPL else " - fringe."))
    left = E.MAX_OVERSEAS - W.teams[code]["overseas"]
    if p["overseas"] and left <= 2: why.append(f"Uses a scarce overseas slot ({left} left).")
    if not p["overseas"] and left == 0: why.append("Overseas slots are full - Indians only.")
    bc = better_count(W, p)
    if bc == 0: why.append(f"Scarcity: best {'overseas' if p['overseas'] else 'Indian'} {r} still available.")
    elif bc <= 2: why.append(f"Scarcity: only {bc} better-rated {'overseas' if p['overseas'] else 'Indian'} {r} left.")
    if p.get("stat_line"): why.append(f"Recent T20 form: {p['stat_line']}.")
    fi, ai, note = p.get("inj") in ("Medium", "High"), p.get("ashes") in ("Medium", "High"), p.get("avail_note") or "injury history"
    if fi and ai: warn.append(f"Fitness ({p['inj']}) and Ashes availability ({p['ashes']}): {note}")
    elif fi: warn.append(f"Fitness risk ({p['inj']}): {note}")
    elif ai: warn.append(f"Availability risk ({p['ashes']}) - Ashes 18 Jun-2 Aug 2027: {note}")
    return why, warn


def release_context(W, p):
    """Why was he released, is he core, and who else could use him? (reasons are INFERRED - iplt20 does not publish them)."""
    rel = W.released_by.get(p["name"])
    if not rel: return None
    t = W.teams[rel]; nd = need_detail(W, rel, p["role"])
    inf = []
    if nd["have"] >= nd["target"]: inf.append(f"{rel} already has {nd['have']} {p['role']}s (target {nd['target']}) - role surplus")
    if p["overseas"] and t["overseas"] >= 7: inf.append(f"{rel} has {t['overseas']} overseas players - slot pressure")
    if p.get("age") and p["age"] >= 34: inf.append(f"age {p['age']}")
    if p.get("form") is not None and p["form"] <= -1: inf.append("recent T20 numbers below par")
    if p.get("inj") in ("Medium", "High"): inf.append("fitness/injury history")
    if p["has_stats"] and p["ipl_m"] < 8: inf.append(f"few IPL games (only {p['ipl_m']} in 2024-26)")
    if not p["has_stats"]: inf.append("no match record found in the loaded data")
    if p["base"] >= 100 and t["purse"] < 3000: inf.append(f"{E.cr(p['base'])} base is heavy on a {E.cr(t['purse'])} purse")
    proven = p["ipl_m"] >= PROVEN_IPL
    ftm = all_fits(W, p)[rel]["fit"]
    others = sorted([f for c, f in all_fits(W, p).items() if c != rel and f["can"]], key=lambda f: -f["fit"])[:3]
    if proven and (nd["score"] >= 0.25 or ftm >= 55):
        verdict, tone = f"RE-BUY CANDIDATE for {rel}: proven ({p['ipl_m']} IPL games 2024-26) and the squad still needs the role.", "good"
    elif proven:
        verdict, tone = f"Proven ({p['ipl_m']} IPL games) but {rel} is well stocked - better value elsewhere.", "mid"
    else:
        verdict, tone = f"Not a core player ({p['ipl_m']} IPL games 2024-26) - judge on fit for other teams.", "low"
    return dict(team=rel, inferred=inf, proven=proven, verdict=verdict, tone=tone, fit_rel=ftm, need_rel=nd["score"], others=others)


def similar_players(W, p, k=5):
    """k nearest neighbours by cosine similarity of style vectors - across the pool and all squads."""
    if not p["has_stats"]: return []
    rows = []
    for x in W.pool:
        if x["id"] != p["id"] and x["has_stats"] and x["role"] == p["role"]:
            rows.append((cos(p["vec"], x["vec"]), x["name"], "In auction" if x["status"] == "pending" else x["status"].title(), x["country"]))
    for c, lst in W.squad.items():
        for r in lst:
            if r["has_stats"] and r["role"] == p["role"]: rows.append((cos(p["vec"], r["vec"]), r["name"], f"{c} squad", "Overseas" if r["overseas"] else "India"))
    rows.sort(key=lambda x: -x[0])
    return rows[:k]


# ---------------------------------------------------------------- backups
def proof_badge(x):
    if x.get("ipl_m", 0) >= PROVEN_IPL: return f"IPL proven ({x['ipl_m']} m)"
    if x.get("ipl_m", 0) > 0: return f"IPL {x['ipl_m']} m"
    if x.get("dom_m", 0) >= 6: return f"Domestic only (SMAT {x['dom_m']} m)"
    if x.get("t20_m", 0) >= 10: return f"T20 record ({x['t20_m']} m)"
    if x.get("has_stats"): return "Thin record"
    return "No record in data"


def worthy(x): return x.get("ipl_m", 0) >= 10 or x.get("dom_m", 0) >= 6 or x.get("t20_m", 0) >= 15


def backup_table(W, code):
    rows = []
    for role in E.ROLES:
        nd = need_detail(W, code, role)
        mem = sorted(nd["members"], key=lambda r: -r["ipl_m"])
        cands = [x for x in W.pool if x["status"] == "pending" and x["role"] == role and (x.get("inj") or "None") in ("None", "Low")
                 and E.can_take(W.teams[code], x)]
        cands.sort(key=lambda x: -(x["rating"] + (3 if x["ipl_m"] >= 10 else 0) + (1.5 if worthy(x) else -2)))
        rows.append(dict(role=role, have=nd["have"], target=nd["target"], proven=nd["proven"], need=nd["score"], members=mem,
                         backups=[(x, proof_badge(x), worthy(x)) for x in cands[:3]]))
    return rows


RISK = {"None": 0, "Low": 1, "Medium": 3, "High": 4}


def cover(W, p, n=3):
    """Replacements if p is unavailable: same role (and pace/spin kind), healthy, still in the pool - with proof badges."""
    def kind(x):
        if x["role"] not in ("BOWL", "AR"): return ""
        st = x.get("style") or ""
        return "pace" if re.search(r"Fast|Medium", st) else "spin" if re.search(r"Spin|Orthodox|Unorthodox", st) else ""
    c = sorted([x for x in W.pool if x["id"] != p["id"] and x["status"] == "pending" and x["role"] == p["role"] and kind(x) == kind(p)
                and kind(x) == kind(p)], key=lambda x: -x["rating"])
    def risk(x): return RISK.get(x.get("inj") or "None", 0) + RISK.get(x.get("ashes") or "None", 0)
    for limit in (0, 1, 2):                      # strict first: nobody with any flag; relax only if too few healthy backups exist
        ok = [x for x in c if risk(x) <= limit and not (limit == 0 and x.get("avail_note"))]
        if len(ok) >= n or limit == 2: c = ok; break
    top = c[:n - 1]; ind = next((x for x in c if not x["overseas"]), None)
    return top + [ind] if ind and ind not in top else c[:n]


# ---------------------------------------------------------------- matchmaking (reverse)
def best_players_for(W, code, n=12, overseas=None):
    key = ("bpf", code, overseas, W.heat, tuple(sorted(W.teams[code][k] for k in ("purse", "squad", "overseas", "bat", "wk", "ar", "bowl"))))
    if key in W._cache: return W._cache[key]
    out = []
    for p in W.pool:
        if p["status"] != "pending": continue
        if overseas is not None and bool(p["overseas"]) != overseas: continue
        f = team_fit(W, p, code)
        if f["can"]: out.append((f["fit"], p, f))
    out.sort(key=lambda x: -x[0]); W._cache[key] = out[:n]
    return out[:n]
