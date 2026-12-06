"""Franchise intel: coaches, captaincy, home-ground lean, rival desperation, stop limits, 'do I have a spot for him'.
Pure python (no Streamlit). All coach/captain facts come from data/*.csv so you can edit them; each row carries a confidence tag."""
import os, re
import pandas as pd
import engine as E

STAFF, CAPS, LEAD, LINKS, VENUE, STYPE = "data/franchise_staff_2027.csv", "data/captains_2027.csv", "data/leadership_2027.csv", "data/coach_links.csv", "data/franchise_venues_2027.csv", "data/squads_2027.csv"
_C = {}


def _n(s): return re.sub(r"[^a-z ]", "", str(s).lower()).strip()


def _csv(path):
    return pd.read_csv(path).fillna("") if os.path.exists(path) else pd.DataFrame()


def data():
    k = tuple(os.stat(p).st_mtime_ns if os.path.exists(p) else 0 for p in (STAFF, CAPS, LEAD, LINKS, VENUE, STYPE))
    if _C.get("k") != k:
        st, ca, le, li, ve, sq = (_csv(p) for p in (STAFF, CAPS, LEAD, LINKS, VENUE, STYPE))
        _C.update(k=k, staff={t: g.to_dict("records") for t, g in st.groupby("team")} if len(st) else {},
                  caps={r["team"]: r for r in ca.to_dict("records")} if len(ca) else {},
                  lead={_n(r["name"]): r["tag"] for r in le.to_dict("records")} if len(le) else {},
                  links=li.to_dict("records") if len(li) else [], venue={r["team"]: r for r in ve.to_dict("records")} if len(ve) else {},
                  stype={(r["team"], r["name"]): r.get("type", "") for r in sq.to_dict("records")} if len(sq) else {})
    return _C


def style_info(style):
    """'LHB RIGHT ARM Fast' -> dict(hand, arm, kind, tag). kind: pace / spin / ''."""
    s = str(style or ""); u = s.upper()
    arm = "L" if "LEFT ARM" in u else "R" if "RIGHT ARM" in u else ""
    kind = "pace" if re.search(r"FAST|MEDIUM", u) else "spin" if re.search(r"SPIN|ORTHODOX", u) else ""
    sub = "off spin" if "OFF SPIN" in u else "leg spin" if "LEG SPIN" in u else "left-arm spin" if (arm == "L" and kind == "spin") else ""
    tag = ("left-arm pace" if arm == "L" else "right-arm pace") if kind == "pace" else (sub or "spin") if kind == "spin" else ""
    return dict(hand="L" if u.startswith("LHB") else "R" if u.startswith("RHB") else "", arm=arm, kind=kind, tag=tag, fast="FAST" in u and "MEDIUM" not in u)


def player_tags(p):
    si = style_info(p.get("style")); tags = set()
    if si["tag"]: tags.add(si["tag"])
    if p["role"] == "WK": tags.add("wicketkeeper")
    if si["kind"] == "pace" and p.get("ipl_m", 0) >= 0: tags.add("pace")
    if si["kind"] == "spin": tags.add("spin")
    if si["hand"] == "L" and p["role"] in ("BAT", "WK", "AR"): tags.add("left-hand batting")
    return tags, si


def coach_links(p, code):
    """[(strength 0..1, text)] - why this franchise's staff might want him. Speciality tags are matched to his bowling/keeping type."""
    D = data(); tags, si = player_tags(p); out = []
    for c in D["staff"].get(code, []):
        spec = {x.strip() for x in str(c["speciality"]).split(";") if x.strip()}
        w = 1.0 if "Head" in c["role"] else 0.8 if "owling" in c["role"] or "atting" in c["role"] else 0.55
        hit = [t for t in spec if t in tags or (t == "pace all-rounder" and p["role"] == "AR" and si["kind"] == "pace")
               or (t == "left-arm pace" and "left-arm pace" in tags)]
        if hit:
            out.append((w, f'{c["name"]} ({c["role"]}) was a {hit[0]} specialist - speaks the same language' + (f' [{c["confidence"]}]' if c["confidence"] not in ("confirmed", "") else "")))
        elif c["nationality"] and c["nationality"] == p["country"] and w >= 0.8:
            out.append((0.3, f'{c["name"]} ({c["role"]}) is also {p["country"]} - comfort/language link (weak)'))
    pn = _n(p["name"])
    for L in D["links"]:
        if _n(L["player"]) == pn and _n(L["coach"]) in {_n(c["name"]) for c in D["staff"].get(code, [])}:
            out.append((1.0, f'Known link: {L["coach"]} - {L["note"]}'))
    return sorted(out, key=lambda x: -x[0])


def captaincy(p, code):
    """Is he captain material, and does `code` need a captain? -> dict(need, material, tag, lines, verdict)."""
    D = data(); cap = D["caps"].get(code, {}); st = str(cap.get("status", "")).lower()
    need = 1.0 if st == "open" else 0.3 if st == "expected" else 0.08 if st else 0.2
    tag = D["lead"].get(_n(p["name"]), "")
    m = 0.55 if tag else 0.0
    if p["role"] in ("BAT", "WK", "AR"): m += 0.15
    if p.get("ipl_m", 0) >= 30: m += 0.15
    if 26 <= (p.get("age") or 0) <= 36: m += 0.1
    if p["overseas"]: m -= 0.2            # an overseas captain must play every game and takes 1 of only 4 overseas XI slots
    if p["role"] == "BOWL" and not tag: m -= 0.1
    m = round(max(0.0, min(1.0, m)), 2); lines = []
    who = cap.get("captain") or "no captain named"
    lines.append(f'{code} captain: {who} ({cap.get("status", "unknown")}). ' + (cap.get("note", "") or ""))
    if tag: lines.append(f"Leadership record: {tag}.")
    if p["overseas"] and m >= .4: lines.append("Overseas captain = guaranteed XI spot and only 3 other overseas slots - a constraint.")
    cands = [c.strip() for c in str(cap.get("candidates", "")).split(";") if c.strip()]
    if cands: lines.append("Names in the frame: " + "; ".join(cands) + ".")
    if st == "open" and m >= .45: verdict = f"CAPTAINCY OPTION: {code}'s captaincy is open and he has the profile - they may pay a premium."
    elif st == "open": verdict = f"{code} are hunting a captain but he is not the type - no premium for leadership."
    elif tag and m >= .5: verdict = f"Leadership depth/vice-captain option for {code}; not a captaincy change."
    else: verdict = f"Not a captaincy factor for {code}."
    return dict(need=need, material=m, tag=tag, lines=lines, verdict=verdict, status=st, open=st == "open")


def venue_fit(p, code):
    v = data()["venue"].get(code); si = style_info(p.get("style"))
    if not v or not si["kind"] or p["role"] not in ("BOWL", "AR"): return 0.5, ""
    lean = v["lean"]
    if lean == "balanced": return 0.5, f'{v["ground"]}: balanced - no bowling-type edge'
    if lean == si["kind"]: return 0.85, f'{v["ground"]} leans {lean} - suits a {si["tag"] or si["kind"]} bowler ({v["note"]})'
    return 0.3, f'{v["ground"]} leans {lean} - less help for a {si["kind"]} bowler'


def variety(p, code):
    """Does this team lack his bowling type? Uses the type column of data/squads_2027.csv."""
    si = style_info(p.get("style")); T = data()["stype"]
    if p["role"] not in ("BOWL", "AR") or not si["kind"]: return 0.5, ""
    mine = [v for (t, n), v in T.items() if t == code and v]
    if len(mine) < 6: return 0.5, ""
    want = {"left-arm pace": ("LAF", "LAM"), "right-arm pace": ("RAF", "RAM"), "off spin": ("OS",), "leg spin": ("LS", "LU"), "left-arm spin": ("SLA", "LU")}.get(si["tag"], ())
    n = sum(1 for v in mine if v in want)
    if not want: return 0.5, ""
    if n == 0: return 0.9, f'{code} has NO {si["tag"]} bowler in the squad - adds variety'
    if n >= 3: return 0.2, f'{code} already has {n} {si["tag"]} bowlers'
    return 0.5, f'{code} has {n} {si["tag"]} bowler(s)'


def intel_score(W, p, code):
    cl = coach_links(p, code); cap = captaincy(p, code)
    cs = min(1.0, sum(x[0] for x in cl[:2]) * 0.8)
    vs, vtxt = venue_fit(p, code); ys, ytxt = variety(p, code)
    s = 0.40 * cs + 0.25 * cap["need"] * cap["material"] + 0.15 * vs + 0.20 * ys
    return dict(score=round(max(0, min(1, s)), 3), coach=cl, cap=cap, venue=vtxt, variety=ytxt)


# ------------------------------------------------------------------ situational mind games (needs the World)
def rivals(W, p, fits, me):
    """Desperation of every team that can legally bid: need + scarcity + unfilled mandatory slots + ability to pay."""
    import advisor as A
    sc = 1.0 if A.better_count(W, p) <= 2 else 0.5 if A.better_count(W, p) <= 5 else 0.0
    rows = []
    for c, f in fits.items():
        if not f["can"]: continue
        t = W.teams[c]; unf = max(0, E.MIN_SQUAD - t["squad"])
        d = 0.45 * f["need"]["score"] + 0.25 * sc + 0.15 * min(1.0, unf / 5) + 0.15 * (1.0 if f["ceiling"] >= f["fair"] else f["ceiling"] / max(f["fair"], 1))
        d *= 0.6 + 0.4 * min(1.0, f["fit"] / 60)
        lab = "DESPERATE" if d >= 0.55 else "keen" if d >= 0.40 else "casual"
        why = []
        if f["need"]["score"] >= .5: why.append(f'{f["need"]["have"]} {p["role"]} vs {f["need"]["target"]} wanted')
        if unf: why.append(f"{unf} must-fill slot(s) to 18")
        if f["iv"]["coach"]: why.append("coach link")
        if f["iv"]["cap"]["open"] and f["iv"]["cap"]["material"] >= .45: why.append("captaincy open")
        rows.append(dict(team=c, d=round(d, 2), label=lab, ceiling=f["ceiling"], cap=f["cap"], purse=t["purse"], why="; ".join(why) or "depth buy"))
    return sorted(rows, key=lambda r: -r["d"])


def stop_limit(W, p, me, fits, plan, pred):
    """What to do about the price: are we pushing someone up, where we stop, what happens if we win."""
    import advisor as A
    rv = [r for r in rivals(W, p, fits, me) if r["team"] != me]
    out = dict(rivals=rv, lines=[], stance="", after=None)
    if not plan: return out
    f = fits[me]; fv = E.fair_value(p); top = rv[0] if rv else None
    desp = [r for r in rv if r["label"] == "DESPERATE"]
    stronger = [r for r in rv if r["ceiling"] > plan["target"]]
    my_need = f["need"]["score"]
    if desp: out["lines"].append("Desperate rivals: " + ", ".join(f'{r["team"]} (ceiling {E.cr(r["ceiling"])})' for r in desp[:3]) + " - expect them to bid past fair value.")
    if stronger and my_need < .4:
        out["stance"] = f'LET HIM GO: {stronger[0]["team"]} can pay {E.cr(stronger[0]["ceiling"])} vs your target {E.cr(plan["target"])} and you do not badly need him. Go to Plan B.'
    elif stronger:
        out["stance"] = f'FIGHT TO THE WALK-AWAY: {stronger[0]["team"]} can outbid your target. Stay in to {E.cr(plan["walk"])}, never beyond.'
    else:
        out["stance"] = f'YOU ARE THE TOP BIDDER: nobody else is projected above {E.cr(plan["target"])} - let rivals open and enter late.'
    if desp and my_need < .35 and len(rv) >= 2:
        r0 = desp[0]; push = max(p["base"], min(r0["ceiling"], plan["walk"]) - E.TICK)
        out["lines"].append(f'Price-push option: {r0["team"]} is desperate and capped near {E.cr(r0["ceiling"])}. Bidding to ~{E.cr(E.r5(push))} drains their purse for later sets - but only if you could live with owning him at that price.')
    after = E.r5(plan["target"]); t = W.teams[me]
    left = t["purse"] - after; sq = t["squad"] + 1; must = max(0, E.MIN_SQUAD - sq)
    out["after"] = dict(price=after, purse=left, squad=sq, must=must, per_slot=left / max(1, must) if must else left,
                        over_fair=after / max(fv, 1), curse=after > 1.15 * fv)
    if out["after"]["curse"]: out["lines"].append(f'Winner\'s-curse zone: at {E.cr(after)} you pay {after / fv:.2f}x model value.')
    if must and left / must < 60: out["lines"].append(f'After winning at {E.cr(after)} you would have only {E.cr(left / must)} per must-fill slot.')
    return out


def spot_check(W, p, me, fits):
    """Would he get a game? Counts proven same-role incumbents ahead of him, the 4-overseas XI rule and room in the squad."""
    t = W.teams[me]; sq = W.squad[me]; lines = []; ok = True
    same = [r for r in sq if r["role"] == p["role"]]
    ahead = [r for r in same if r["ipl_m"] > max(p["ipl_m"], 0) and not r.get("fragile")]
    if not E.can_take(t, p):
        lines.append(("bad", "Cannot take him: squad is full or overseas slots are used up.")); return dict(ok=False, lines=lines, ahead=ahead)
    lines.append(("good" if t["squad"] < E.TARGET_SIZE else "warn", f'Squad {t["squad"]} -> {t["squad"] + 1}. ' + (f'Inside your intended {E.TARGET_SIZE}.' if t["squad"] < E.TARGET_SIZE else f'Pushes you past your intended {E.TARGET_SIZE} (legal up to {E.MAX_SQUAD}).')))
    k = len(ahead)
    xi_slots = {"BAT": 4, "WK": 1, "AR": 2, "BOWL": 4}[p["role"]]
    if k >= xi_slots: lines.append(("warn", f'{k} {p["role"]}s with more IPL games are ahead of him (≈{xi_slots} XI places) - bench/impact-sub unless injuries strike.')); ok = False
    else: lines.append(("good", f'Only {k} proven {p["role"]}(s) ahead of him - realistic XI contender.'))
    if p["overseas"]:
        ov = [r for r in sq if r["overseas"]]; ov_ahead = [r for r in ov if r["ipl_m"] > p["ipl_m"] and not r.get("fragile")]
        if len(ov_ahead) >= 4: lines.append(("warn", f'4-overseas XI rule: {len(ov_ahead)} proven overseas already ahead of him - he would rarely play.')); ok = False
        else: lines.append(("good", f'Overseas XI: {len(ov_ahead)} proven overseas ahead - room for him among the 4.'))
    if t["squad"] + 1 < E.MIN_SQUAD: lines.append(("warn", f'Still {E.MIN_SQUAD - t["squad"] - 1} short of the 18 minimum after this buy.'))
    return dict(ok=ok, lines=lines, ahead=ahead)
