"""Franchise intel: coaches, captaincy, home-ground lean, rival desperation, stop limits, 'do I have a spot for him'.
Pure python (no Streamlit). All coach/captain facts come from data/*.csv so you can edit them; each row carries a confidence tag."""
import os, re
import pandas as pd
import engine as E

import config
_C = {}


def _paths():
    P = config.get()["path"]; return [P.get(k, "") for k in ("staff", "captains", "leadership", "coach_links", "venues", "squads")] + [config.get()["shared"]["history"]]


def _n(s): return re.sub(r"[^a-z ]", "", str(s).lower()).strip()


def _csv(path):
    return pd.read_csv(path).fillna("") if os.path.exists(path) else pd.DataFrame()


def data():
    ps = _paths() + [os.path.join("data", "coach_stints.csv")]; k = (config.get()["slug"],) + tuple(os.stat(p).st_mtime_ns if os.path.exists(p) else 0 for p in ps)
    if _C.get("k") != k:
        st, ca, le, li, ve, sq, hi = (_csv(p) for p in ps[:7])
        _C.update(k=k, staff={t: g.to_dict("records") for t, g in st.groupby("team")} if len(st) else {},
                  caps={r["team"]: r for r in ca.to_dict("records")} if len(ca) else {},
                  lead={_n(r["name"]): r["tag"] for r in le.to_dict("records")} if len(le) else {},
                  links=li.to_dict("records") if len(li) else [], venue={r["team"]: r for r in ve.to_dict("records")} if len(ve) else {},
                  stype={(r["team"], r["name"]): r.get("type", "") for r in sq.to_dict("records")} if len(sq) else {},
                  hist=hi.to_dict("records") if len(hi) else [], stints=_csv(os.path.join("data", "coach_stints.csv")).to_dict("records"))
    return _C


GENERIC = {"batter", "young", "young batter", "pace", "spin", "bowling", "confidence", "franchise-building", "fearless", "opener", "action fix"}


def style_info(style):
    """'LHB RIGHT ARM Fast' -> dict(hand, arm, kind, tag). kind: pace / spin / ''."""
    s = str(style or ""); u = s.upper()
    arm = "L" if "LEFT ARM" in u else "R" if "RIGHT ARM" in u else ""
    kind = "pace" if re.search(r"FAST|MEDIUM", u) else "spin" if re.search(r"SPIN|ORTHODOX", u) else ""
    sub = "off spin" if "OFF SPIN" in u else "leg spin" if "LEG SPIN" in u else "left-arm spin" if (arm == "L" and kind == "spin") else ""
    tag = ("left-arm pace" if arm == "L" else "right-arm pace") if kind == "pace" else (sub or "spin") if kind == "spin" else ""
    return dict(hand="L" if u.startswith("LHB") else "R" if u.startswith("RHB") else "", arm=arm, kind=kind, tag=tag, fast="FAST" in u and "MEDIUM" not in u)


def player_tags(p, W=None):
    """Archetype tags used to match a player to a coach's track record (all derived from the data we have)."""
    si = style_info(p.get("style")); tags = set()
    if si["tag"]: tags.add(si["tag"])
    if si["kind"] == "pace": tags.add("pace")
    if si["kind"] == "spin": tags.add("spin")
    if p["role"] == "WK": tags |= {"wicketkeeper", "batter"}
    if p["role"] in ("BAT", "AR"): tags.add("batter")
    if p["role"] == "AR": tags.add("all-rounder")
    if p["role"] == "BAT": tags.add("opener")
    uncapped = str(p.get("cu") or "").lower() == "uncapped"
    if uncapped: tags.add("uncapped")
    if (p.get("age") or 99) <= 24: tags |= {"young", "young batter"} if "batter" in tags else {"young"}
    if si["hand"] == "L" and p["role"] in ("BAT", "WK", "AR"): tags.add("left-hand batting")
    if p.get("form") is not None and p["form"] <= -1: tags.add("form dip")
    rel = (W.released_by.get(p["name"]) if W else None)
    if rel and p.get("ipl_m", 0) >= 8: tags.add("comeback")
    return tags, si


def coach_links(p, code, W=None):
    """[(strength 0..1, text, kind)] - evidence-based reasons this franchise's CURRENT staff may want him.
    kind: 'direct' (coached this very player), 'pattern' (has improved similar players), 'background' (his own playing type).
    Sources: data/coach_history.csv (global, sourced) + this auction's coach_links.csv (your manual links)."""
    D = data(); tags, si = player_tags(p, W); out = []; staff = D["staff"].get(code, []); names = {_n(c["name"]): c for c in staff}
    pn = _n(p["name"]); seen = set()
    for L in D["links"]:                                        # your own manual links win
        if _n(L["player"]) == pn and _n(L["coach"]) in names:
            out.append((1.0, f'{L["coach"]}: {L["note"]}', "direct")); seen.add(_n(L["coach"]))
    for h in D["hist"]:
        cn = _n(h["coach"])
        if cn not in names: continue
        rt = {x.strip() for x in str(h["tags"]).split(";") if x.strip()}
        src = f' [{h["confidence"]}]' if h.get("confidence") and not str(h["confidence"]).startswith("sourced") or "role only" in str(h.get("confidence")) else ""
        where = f'{h["org"]}, {h["period"]}'
        if _n(h["player"]) == pn:
            out.append((1.0, f'COACHED HIM BEFORE - {h["coach"]} at {where}: {h["evidence"]}{src}', "direct")); continue
        ov = (rt & tags) - GENERIC                              # generic tags alone ('pace', 'batter'...) are too weak to count
        ov2 = rt & tags
        if ov:
            w = 1.0 if "Head" in names[cn]["role"] else 0.8 if "owling" in names[cn]["role"] or "entor" in names[cn]["role"] else 0.6
            out.append((round(min(0.7, 0.3 + 0.12 * len(ov2)) * w, 2), f'PATTERN - {h["coach"]} at {where}, similar player{(" (" + h["player"] + ")") if h["player"] else " type"}: {h["evidence"]}{src}', "pattern"))
    got = {_n(t.split(" - ")[1].split(" at ")[0]) for _, t, k in out if " - " in t}
    for c in staff:                                             # background only when the coach has no sourced history match
        if _n(c["name"]) in seen or _n(c["name"]) in got: continue
        spec = {x.strip() for x in str(c["speciality"]).split(";") if x.strip()}
        rare = {"left-arm pace", "left-arm spin", "wicketkeeper"} & spec & tags
        if rare and any(k in c["role"] for k in ("Head", "owling", "Mentor")):
            out.append((0.2, f'{c["name"]} ({c["role"]}) himself played as a {sorted(rare)[0]} - background only, no sourced coaching record yet', "background"))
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
    cl = coach_links(p, code, W); cap = captaincy(p, code)
    cs = min(1.0, sum(x[0] for x in cl[:2]))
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


# ---------------------------------------------------------------- one-player dossier
def _year(x):
    m = re.match(r"\d{4}", str(x)); return int(m.group()) if m else 0


def shared_teams(p, code, S):
    """Coaches of `code` who were at a team (franchise or country) this player played for, in the same years.
    -> [(strength, text)]. Uses coach_stints.csv + the team/season rows in the stats file + his current IPL team."""
    D = data(); staff = {_n(c["name"]): c for c in D["staff"].get(code, [])}; out = []
    spells = list(S["idx"][p["pid"]].get("tseason", [])) if S and p.get("pid") in (S or {}).get("idx", {}) else []
    cur = (p.get("ipl_team") or "")
    import stats as ST
    if cur: spells.append((ST.TEAM_KEY.get(cur, cur.lower()), 2026, "ipl"))
    for s in D["stints"]:
        if _n(s["coach"]) not in staff: continue
        a, b = _year(s["from"]), (_year(s["to"]) or 2026); key = str(s["key"]).lower(); hit = []
        for team, yr, comp in spells:
            if key in str(team).lower() and a <= yr <= b: hit.append(yr)
        if hit:
            yrs = sorted(set(hit)); span = f"{yrs[0]}" if len(yrs) == 1 else f"{yrs[0]}-{yrs[-1]}"
            out.append((0.9, f'Same team: {s["coach"]} was {s["role"]} at {s["org"]} ({s["from"]}-{s["to"] or "now"}) while {p["name"].split()[-1]} played there ({span}) - they know each other [{s["confidence"]}]'))
    return out


def staff_links(p, code):
    """Softer but still real links between a player and a franchise's staff: same home country, and batting-side staff for a batter / bowling-side staff for a bowler.
    -> [(strength, text, kind)]. kind: 'country' or 'role'."""
    D = data(); out = []; tags, si = player_tags(p); role = p["role"]; surname = p["name"].split()[-1]
    for c in D["staff"].get(code, []):
        nat = str(c.get("nationality", "")); r = str(c.get("role", "")); spec = {x.strip() for x in str(c.get("speciality", "")).split(";") if x.strip()}
        senior = any(k in r for k in ("Head", "Batting", "Bowling", "Mentor", "Director"))
        if nat and _n(nat) == _n(p.get("country", "")) and senior:
            out.append((0.6, f'Same country: {c["name"]} ({r}, {nat}) is a countryman of {surname} - knows his domestic and national set-up first-hand', "country"))
        side = ("batting" in r.lower() and role in ("BAT", "WK", "AR")) or ("bowling" in r.lower() and role in ("BOWL", "AR"))
        head = "Head" in r and True
        shared = spec & tags
        if role in ("BAT", "WK"): shared -= {"pace", "spin", "right-arm pace", "left-arm pace", "off spin", "leg spin", "left-arm spin"}
        if role == "BOWL": shared -= {"batter", "opener", "left-hand batting", "young batter"}
        if side or (head and shared):
            why = f'; his own speciality ({", ".join(sorted(shared))}) matches {surname}' if shared else ""
            out.append((0.5 if side else 0.4, f'{c["name"]} ({r}) works directly with {"batters" if role != "BOWL" else "bowlers"}{why}', "role"))
        elif shared and senior:
            out.append((0.3, f'{c["name"]} ({r}) is a specialist in {sorted(shared)[0]}, which is {surname}\'s type', "role"))
    return out


def player_dossier(p, S, W, me, others):
    """Everything about ONE player for the Room page: coach links per team, skills, pitch record. Only computed for the selected player."""
    import stats as ST
    teams = [me] + [c for c in others if c != me]; coach = {}
    for c in teams:
        rows = [(s, t, k) for s, t, k in coach_links(p, c, W)] + [(s, t, "shared") for s, t in shared_teams(p, c, S)] + staff_links(p, c)
        rows.sort(key=lambda x: -x[0]); coach[c] = rows
    pid = p.get("pid"); D = data()
    import advisor as A
    need = {}
    for c in teams:
        nd = A.need_detail(W, c, p["role"]); need[c] = f'{c} has {nd["have"]} {p["role"]} vs a target of {nd["target"]} ({nd["score"]:.0%} need)' + (" - captaincy still open" if (data()["caps"].get(c, {}).get("status", "").lower() == "open" and p["role"] in ("BAT", "WK", "AR")) else "")
    return dict(need=need, coach=coach, skills=ST.skills(S, pid), pitches=ST.pitch_lines(S, pid),
                grounds={c: ST.ground_record(S, pid, (D["venue"].get(c) or {}).get("keyword")) for c in teams})
