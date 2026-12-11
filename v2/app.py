import os
os.chdir(os.path.dirname(os.path.abspath(__file__)))   # run from the app's own folder (needed when hosted from a subfolder)
import html, time
import pandas as pd, streamlit as st
import config
CFG = config.boot()
import db, engine as E, stats, advisor as A, intel as I, photos, ui
try: import sync
except ImportError: sync = None

st.set_page_config(page_title=f"{CFG['name']} War Room", page_icon="🏏", layout="wide", initial_sidebar_state="expanded")
db.init()

# ------------------------------------------------------------------ cached heavy work (this is what makes it fast)
def _stamp(): return (stats.mtime(), stats.mtime(stats.OVERRIDES))

@st.cache_resource(show_spinner="Loading match data…")
def get_stats(stamp): return stats.load(stamp)

@st.cache_resource(show_spinner="Matching players to their records (first run only)…")
def get_profiles(stamp):
    return A.compute_profiles(get_stats(stamp), db.get_players(), db.get_squad())

@st.cache_resource(show_spinner=False)
def get_world(dbv, stamp):
    return A.build_world(db.get_teams(), db.get_squad(), db.get_players(), get_profiles(stamp), db.sales_detail())

S = get_stats(_stamp())
W = get_world(db.version(), _stamp())
_live = st.session_state.get("live_level", True)
if _live: st.session_state["scale"] = min(1.5, max(0.5, round(W.heat / 0.05) * 0.05))      # slider follows the room by itself
_want = 1.0 if _live else st.session_state.get("scale", 1.0) / max(W.heat, 0.01)           # slider = TOTAL price level; heat is already inside the ceilings
if getattr(W, "scale", None) is None or abs(W.scale - _want) > 1e-9: W.scale = _want; W._cache.clear()
if E.TARGET_SIZE != st.session_state.get("tsize", 22): E.set_size(st.session_state.get("tsize", 22)); W._cache.clear()
teams = W.teams
pending = [p for p in W.pool if p["status"] == "pending"]
ss = st.session_state

# ------------------------------------------------------------------ sidebar
with st.sidebar:
    st.markdown("### 🏏 War Room")
    me = st.selectbox("My franchise", list(teams), format_func=lambda c: f"{c} · {ui.THEME[c][3]}", key="me")
    strict = st.checkbox("Enforce squad-minimum reserve", True, help="Blocks a bid if the purse left couldn't fill the squad to the minimum at the minimum base price each.")
    use_photos = st.checkbox("Show player photos (Wikimedia)", True, help="Looked up once per player, cached in data/player_images.csv. Paste your own URLs there to override.")
    st.divider()
    n_pool = len(W.pool); n_match = sum(1 for p in W.pool if p["has_stats"]); n_sq = sum(len(v) for v in W.squad.values()); n_sqm = sum(1 for v in W.squad.values() for r in v if r["has_stats"])
    st.caption(f"📊 Stats matched: **{n_match}/{n_pool}** pool · **{n_sqm}/{n_sq}** squad players" if S else "📊 No stats file - run scripts/build_stats.py")
    st.checkbox("Price level follows the live sales", True, key="live_level",
                help="On: the price level moves by itself as you record sales (cheap room -> lower, hot room -> higher). Off: you set it by hand.")
    st.slider("Price level (× model value)", 0.5, 1.5, step=0.05, key="scale", disabled=ss.get("live_level", True),
              help="1.00 = teams pay what the model thinks a player is worth. Below 1 = bids run cheaper, above 1 = hotter. Every team's maximum price scales with this.")
    if W.sales:
        _r = [s_["price"] / E.fair_value(dict(base=s_["base"], rating=s_["rating"])) for s_ in W.sales if E.fair_value(dict(base=s_["base"], rating=s_["rating"])) > 0]
        if _r: st.caption(f"Last sale **{_r[-1]:.2f}×** · average **{sum(_r) / len(_r):.2f}×** over {len(_r)} sale(s). The live level is damped until about 8 sales, so one odd sale can't swing it.")
    tsize = st.slider("Squad size I expect to finish at", E.MIN_SQUAD, E.MAX_SQUAD, max(E.MIN_SQUAD, min(E.MAX_SQUAD, E.BASE_SIZE)), 1, key="tsize",
                      help="Teams may stop anywhere between the minimum and maximum squad size. Role targets scale to this; once a team reaches it, its need drops to 35%.")
    st.multiselect("Priority roles for my team", E.ROLES, key="prio", help="Roles you will pay up for (e.g. WK if you badly need a keeper-captain). They get a bigger share of your free purse in the budget plan.")
    up = st.file_uploader("Load player pool (CSV)", type="csv", help="columns: name,country,role,base_cr,set[,rating]")
    if up: st.success(f"Added {db.load_players(pd.read_csv(up))} players"); st.rerun()
    if sync and st.button("Try loading pool from iplt20.com"):
        try: st.success(f"Added {db.load_players(sync.fetch_pool())} players"); st.rerun()
        except Exception as e: st.warning(f"Live pool unavailable: {e}")
    if st.button("Reset mock auction"): ss.pop("fx", None); ss.pop("pid", None); ss["last_pid"] = 0; db.reset_baseline(); st.rerun()

# ------------------------------------------------------------------ theme + header
st.markdown(ui.css(me), unsafe_allow_html=True)
t_me = teams[me]
prio = ss.get("prio", [])
bp = A.budget_plan(W, me, tuple(prio))
bp_top = max([r for r in bp["rows"] if r["slots"]] or bp["rows"], key=lambda r: r["budget"])
spent_me = sum(s["price"] for s in W.sales if s["team"] == me)
st.markdown(f'<div class="brand"><div><h1>{html.escape(CFG["name"])} · War Room</h1><small>{html.escape(CFG["date"])} · {html.escape(CFG["venue"])} · {"RTM on" if CFG["rtm"] else "no RTM"} · squad {E.MIN_SQUAD}-{E.MAX_SQUAD} · max {E.MAX_OVERSEAS} overseas</small></div>'
            f'<div><span class="pill">{me} · {ui.THEME[me][3]}</span></div></div>', unsafe_allow_html=True)
st.markdown('<div class="kpis">' + ui.kpi("Purse left", E.cr(t_me["purse"])) + ui.kpi("Squad", f'{t_me["squad"]} <small style="font-size:.7rem;color:#9aa4b2">{"must add " + str(E.MIN_SQUAD - t_me["squad"]) + f" to reach {E.MIN_SQUAD}" if t_me["squad"] < E.MIN_SQUAD else f"{E.MIN_SQUAD} met · room for " + str(E.MAX_SQUAD - t_me["squad"]) + " more"}</small>')
            + ui.kpi("Overseas", f'{t_me["overseas"]}/{E.MAX_OVERSEAS}') + ui.kpi("Spent this auction", E.cr(spent_me))
            + ui.kpi("Top role budget", f'{bp_top["role"]} · {E.cr(bp_top["per_player"])}' + ' <small style="font-size:.7rem;color:#9aa4b2">per player</small>') + '</div>', unsafe_allow_html=True)

fxd = ss.get("fx")
if fxd:
    el = time.time() - fxd["ts"]
    if el < ui.FX_SECONDS: st.markdown(ui.fx(fxd["team"], fxd["name"], fxd["price"], fxd.get("vs", ""), el), unsafe_allow_html=True)
    else: ss.pop("fx", None)

PAGES = ["🔨 Room", "🧩 Matchmaking", "🛡 Squad", "📊 Teams", "🇮🇳 Pool", "🩺 Fitness & availability", "🏟 Franchise intel", "🧠 How it works", "📜 Log"]
page = st.radio("page", PAGES, horizontal=True, label_visibility="collapsed", key="page")


def photo_for(p):
    return photos.get(p["name"], fetch=use_photos) if use_photos else None


def money(x): return E.cr(x)


# ================================================================== AUCTION ROOM
if page == PAGES[0]:
    if not pending: st.info("No pending players left.")
    else:
        ids = [p["id"] for p in pending]
        if ss.get("pid") not in ids: ss["pid"] = next((i for i in ids if i > ss.get("last_pid", 0)), ids[0])
        pid = ss["pid"]; k = ids.index(pid)

        def go(i): ss["pid"] = i; ss["q"] = ""
        cur_set = W.pool_by_id[pid]["set_name"]
        nxt_set = next((i for i in ids[k:] if W.pool_by_id[i]["set_name"] != cur_set), None)
        n1, n2, n3, n4, n5 = st.columns([.9, .9, 1.2, 2.4, 1.6])
        n1.button("◀ Prev", on_click=go, args=(ids[k - 1],), disabled=k == 0, width="stretch")
        n2.button("Next ▶", on_click=go, args=(ids[min(k + 1, len(ids) - 1)],), disabled=k == len(ids) - 1, width="stretch")
        n3.button(f"⏭ Next set", on_click=go, args=(nxt_set,), disabled=nxt_set is None, width="stretch", help="Skip the rest of this set")
        q = n4.text_input("Find player", key="q", placeholder="🔍 type a name and press Enter - e.g. 'jan'", label_visibility="collapsed")
        n5.caption(f"Set **{cur_set}** · lot {k + 1} of {len(ids)} pending")
        if q:
            hits = [i for i in ids if q.lower() in W.pool_by_id[i]["name"].lower()][:6]
            hc = st.columns(max(1, len(hits)))
            for col, i in zip(hc, hits): col.button(f"{W.pool_by_id[i]['name']} · {W.pool_by_id[i]['role']}", key=f"hit{i}", on_click=go, args=(i,), width="stretch")
            if not hits: st.caption("No pending player matches that name.")
        deck = ids[k + 1:k + 7]
        if deck:
            st.caption("On deck - click to jump")
            dc = st.columns(len(deck))
            for col, i in zip(dc, deck):
                x = W.pool_by_id[i]; col.button(f"{x['name']}\n{x['role']} · {money(x['base'])}", key=f"deck{i}", on_click=go, args=(i,), width="stretch")
        p = W.pool_by_id[pid]
        rc = A.release_context(W, p); pred = A.predict(W, p); fits = A.all_fits(W, p); plan = A.bid_plan(W, p, me, tuple(prio))
        chips = ui.chip(p["role"], "team") + ui.chip("Overseas" if p["overseas"] else "Indian") + ui.chip(p["cu"] or "") + ui.chip(f"Age {p['age']}") + ui.chip(f"Set {p['set_name']}")
        if rc: chips += ui.chip(f"Released by {rc['team']}", "warn")
        if p["inj"] in ("Medium", "High"): chips += ui.chip(f"Fitness: {p['inj']}", "bad")
        if p["ashes"] in ("Medium", "High"): chips += ui.chip(f"Ashes: {p['ashes']}", "warn")
        chips += ui.chip(A.proof_badge(p), "good" if A.worthy(p) else "")
        if p["dom_m"]: chips += ui.chip(f"SMAT {p['dom_m']} m")
        form = f'form {p["form"]:+d}' if p["form"] is not None else "no form data"
        st.markdown(f'<div class="card hero">{ui.avatar(p["name"], photo_for(p))}<div style="flex:1"><h2>{html.escape(p["name"])}</h2>'
                    f'<div class="sub">{html.escape(p["country"])} · base {money(p["base"])} · IPL 2026: {p["ipl_team"] or "no team"} · {form}</div>{chips}'
                    f'<div class="sub" style="margin-top:.3rem">{html.escape(p["stat_line"] or "No 2024-26 match record found for this player in the loaded data.")}'
                    f'{(" · SMAT 26-27 (manual): " + html.escape(p["smat"])) if p["smat"] else ""}</div></div>{ui.ring(p["rating"])}</div>', unsafe_allow_html=True)

        c1, c2, c3 = st.columns([1.1, 1.1, 1.3])
        with c1:
            if plan is None: body = f'<div class="verdict stop">🚫 {me} cannot take this player (squad full, overseas full or purse too thin).</div>'
            else:
                f = plan["fit"]
                body = (f'<div class="row3"><div><div class="lbl">Open</div><div class="big">{money(plan["open"])}</div></div><div><div class="lbl">Target</div><div class="big">{money(plan["target"])}</div></div>'
                        f'<div><div class="lbl">Walk away</div><div class="big">{money(plan["walk"])}</div></div></div><div style="margin-top:.7rem" class="lbl">Fit for {me}: {f["fit"]:.0f}/100 · {f["label"]}</div>{ui.bar(f["fit"])}'
                        f'<div class="lbl">Role need {f["need"]["score"]:.0%} ({f["need"]["have"]} {p["role"]} vs target {f["need"]["target"]}) · hard cap {money(plan["cap"])}</div>'
                        + (f'<div class="lbl" style="margin-top:.3rem">{p["role"]} budget: {money(plan["role_budget"])} per player ({money(plan["role_budget_total"])} total for the role)</div>'
                           + (f'<div class="chip warn">Target is above your {p["role"]} budget - paying up starves other roles</div>' if plan["target"] > 1.5 * plan["role_budget"] else "") if plan["role_budget"] else
                           f'<div class="lbl" style="margin-top:.3rem">You are not planning to add more {p["role"]}s - he would be a surplus buy</div>'))
            st.markdown(ui.card(f"Advice for {me}", body), unsafe_allow_html=True)
        with c2:
            if pred["buyer"]:
                b = pred["buyer"]; fv = E.fair_value(p)
                tag = "cheap" if pred["hammer"] < 0.9 * fv else "expensive" if pred["hammer"] > 1.15 * fv else "about fair"
                rows = "".join(f'<span class="chip {"team" if f["team"] == b else ""}">{f["team"]} {pred["share"][f["team"]]:.0%}</span>' for f in pred["live"][:6])
                body = (f'<div class="row3"><div><div class="lbl">Likely buyer</div><div class="big">{b}</div></div><div><div class="lbl">Predicted hammer</div><div class="big">{money(pred["hammer"])}</div></div>'
                        f'<div><div class="lbl">vs model value</div><div class="big" style="font-size:1.3rem">{tag}</div></div></div>'
                        f'<div style="margin-top:.6rem" class="lbl">Contention share (fit² × ceiling) · market heat {W.heat:.2f}×</div>{rows}')
            else: body = '<div class="verdict stop">No team can legally take him at base price - likely UNSOLD.</div>'
            st.markdown(ui.card("Predicted outcome", body), unsafe_allow_html=True)
        with c3:
            why, warn = A.explain(W, p, me)
            body = '<ul class="why">' + "".join(f"<li>{html.escape(w)}</li>" for w in why) + "</ul>" + "".join(f'<div class="chip warn">⚠ {html.escape(w)}</div>' for w in warn)
            st.markdown(ui.card(f"Why {me} would take him", body), unsafe_allow_html=True)

        # ---- live bid check
        lb, lv = st.columns([1, 3])
        cur = lb.number_input("Current bid on the floor (₹ Cr)", min_value=0.0, value=round(p["base"] / 100, 2), step=0.05, format="%.2f", key=f"live_{pid}")
        if plan:
            curl = int(round(cur * 100))
            if curl <= plan["target"]: k, m = "go", f"✅ BID — {money(curl)} is at/below your target {money(plan['target'])}. Next bid up to {money(plan['walk'])} is still sensible."
            elif curl <= plan["walk"]: k, m = "stretch", f"⚠ STRETCH — {money(curl)} is above target {money(plan['target'])}; walk away at {money(plan['walk'])}."
            else: k, m = "stop", f"⛔ STOP — {money(curl)} is beyond walk-away {money(plan['walk'])}" + (f"; likely hammer was {money(pred['hammer'])}." if pred["hammer"] else ".")
            lv.markdown(f'<div class="verdict {k}" style="margin-top:1.7rem">{m}</div>', unsafe_allow_html=True)

        # ---- rival intel
        rows = []
        for f in sorted(fits.values(), key=lambda f: -f["fit"]):
            t = teams[f["team"]]; nd = f["need"]
            rows.append({"Team": f["team"], "Purse": money(t["purse"]), f"To {E.MIN_SQUAD}": max(0, E.MIN_SQUAD - t["squad"]), f"Room to {E.MAX_SQUAD}": E.MAX_SQUAD - t["squad"], "Ovs slots": E.MAX_OVERSEAS - t["overseas"],
                         f"{p['role']} have/target": f'{nd["have"]}/{nd["target"]}', "Role need": nd["score"] * 100, "Fit": f["fit"], "Max legal bid": money(f["cap"]) if f["can"] else "—",
                         "Likely ceiling": money(f["ceiling"]) if f["can"] else "out", "Contention": pred["share"].get(f["team"], 0) * 100,
                         "Why they'd bid": A.explain(W, p, f["team"])[0][0] if f["can"] else "cannot take"})
        st.markdown("**Rival intel** — who needs him, who can afford him, who wins")
        st.dataframe(pd.DataFrame(rows), hide_index=True, width="stretch", column_config={
            "Role need": st.column_config.ProgressColumn("Role need", min_value=0, max_value=100, format="%d%%"),
            "Fit": st.column_config.ProgressColumn("Fit", min_value=0, max_value=100, format="%d"),
            "Contention": st.column_config.ProgressColumn("Contention", min_value=0, max_value=100, format="%d%%")})

        # ---- mind games
        st.markdown("### 🧠 Mind games")
        iv_me = fits[me]["iv"]; stp = I.stop_limit(W, p, me, fits, plan, pred); spot = I.spot_check(W, p, me, fits)
        g1, g2 = st.columns(2)
        with g1:
            cp = iv_me["cap"]; body = f'<div class="verdict {"go" if cp["open"] and cp["material"] >= .45 else "stretch" if cp["tag"] else "stretch"}" style="margin:.1rem 0 .5rem">{html.escape(cp["verdict"])}</div>'
            body += f'<div class="lbl">Captain material</div>{ui.bar(cp["material"] * 100)}' + "".join(f'<div class="sub" style="font-size:.85rem">• {html.escape(l)}</div>' for l in cp["lines"])
            hunt = [(c, fits[c]["iv"]["cap"]) for c in teams if fits[c]["can"] and fits[c]["iv"]["cap"]["open"] and fits[c]["iv"]["cap"]["material"] >= .45]
            if hunt: body += '<div class="lbl" style="margin-top:.5rem">Captaincy-hunting rivals</div>' + "".join(ui.chip(f"{c} (open)", "warn") for c, _ in hunt)
            st.markdown(ui.card("👑 Captaincy", body), unsafe_allow_html=True)
        with g2:
            body = f'<div class="sub">Full coach, skills and pitch picture for <b>{html.escape(p["name"])}</b> is in the panel below.</div>'
            body += f'<div class="lbl" style="margin-top:.5rem">Venue and variety for {me}</div>' + "".join(f'<div class="sub" style="font-size:.85rem">{html.escape(t)}</div>' for t in (iv_me["venue"], iv_me["variety"]) if t)
            st.markdown(ui.card("🏟 Home ground & balance", body), unsafe_allow_html=True)
        dos = I.player_dossier(p, S, W, me, [r["team"] for r in stp["rivals"][:3]])
        st.markdown(f"#### 🎓 Coaches, skills & pitches - {p['name']}")
        d1, d2, d3 = st.columns(3)
        ICON = {"direct": "🎯", "shared": "🤝", "pattern": "📈", "country": "🌍", "role": "🧢", "background": "•"}
        with d1:
            body = ""
            for c, rows in dos["coach"].items():
                body += f'<div class="lbl">{c}{" (you)" if c == me else ""} · {html.escape(dos["need"][c])}</div>'
                body += "".join(f'<div class="dl">{ICON.get(k, "•")} {html.escape(t)}</div>' for _, t, k in rows[:4]) or '<div class="dl sub">No sourced link between his career and this staff.</div>'
            body += '<div class="lbl" style="margin-top:.5rem">🎯 coached him before · 🤝 same team, same years · 📈 improved a similar player · 🌍 same country · 🧢 staff who work with his type · • background</div>'
            st.markdown(ui.card("Coach connections", body), unsafe_allow_html=True)
        with d2:
            body = f'<div class="dl">📋 {html.escape(p["stat_line"])}</div>' if p.get("stat_line") else ""
            body += "".join(f'<div class="dl">{"✅" if k == "good" else "⚠️" if k == "warn" else "•"} {html.escape(t)}</div>' for k, t in dos["skills"]) or '<div class="dl sub">Not enough ball-by-ball data on him to call a standout skill.</div>'
            st.markdown(ui.card("Skills that help a team", body), unsafe_allow_html=True)
        with d3:
            body = "".join(f'<div class="dl">{"✅" if k == "good" else "⚠️" if k == "warn" else "•"} {html.escape(t)}</div>' for k, t in dos["pitches"]) or '<div class="dl sub">No pitch-split data for him yet.</div>'
            for c, g in dos["grounds"].items():
                if g: body += f'<div class="lbl">At {c} home ground</div><div class="dl">{html.escape(g)}</div>'
            st.markdown(ui.card("Pitches & grounds", body), unsafe_allow_html=True)
        g3, g4 = st.columns(2)
        with g3:
            kind = "stop" if stp["stance"].startswith("LET") else "stretch" if stp["stance"].startswith("FIGHT") else "go"
            body = f'<div class="verdict {kind}" style="margin:.1rem 0 .5rem">{html.escape(stp["stance"] or "You cannot bid for him.")}</div>'
            body += "".join(f'<div style="font-size:.85rem">• {html.escape(l)}</div>' for l in stp["lines"])
            if plan: body += f'<div class="lbl" style="margin-top:.5rem">Your stop limit</div><div class="big">{money(plan["walk"])}</div><div class="lbl">target {money(plan["target"])} · legal cap {money(plan["cap"])}</div>'
            st.markdown(ui.card("🔥 Bidding war & stop limit", body), unsafe_allow_html=True)
            st.dataframe(pd.DataFrame([{"Team": r["team"], "Desperation": r["d"] * 100, "Mood": r["label"], "Ceiling": money(r["ceiling"]), "Why": r["why"]} for r in stp["rivals"][:6]]), hide_index=True, width="stretch",
                         column_config={"Desperation": st.column_config.ProgressColumn("Desperation", min_value=0, max_value=100, format="%d")})
        with g4:
            body = "".join(f'<div style="font-size:.88rem">{"✅" if k == "good" else "⚠️" if k == "warn" else "⛔"} {html.escape(t)}</div>' for k, t in spot["lines"])
            af = stp["after"]
            if af: body += (f'<div class="lbl" style="margin-top:.6rem">If you win at your target</div><div class="row3"><div><div class="lbl">Purse left</div><div class="big">{money(af["purse"])}</div></div>'
                            f'<div><div class="lbl">Squad</div><div class="big">{af["squad"]}</div></div><div><div class="lbl">{"Per must-fill" if af["must"] else "Spare"}</div><div class="big">{money(af["per_slot"])}</div></div></div>')
            pb = [c for c in A.cover(W, p) if E.can_take(teams[me], c)][:3]
            body += '<div class="lbl" style="margin-top:.6rem">Plan B if you lose him</div>' + ("".join(ui.chip(f'{c["name"]} · {c["rating"]} · {money(c["base"])}') for c in pb) or "—")
            st.markdown(ui.card("🪑 Do I have a spot for him?", body), unsafe_allow_html=True)
            chk = []
            if p["inj"] in ("Medium", "High") or p["ashes"] in ("Medium", "High"): chk.append("Availability risk - confirm before paying a premium.")
            if pred["unsold_risk"] if "unsold_risk" in pred else False: chk.append("Could go UNSOLD - he may return in the accelerated round at base.")
            if p["overseas"]: chk.append((f'Overseas fee cap {money(E.OVERSEAS_CAP)}; ' if E.OVERSEAS_CAP else '') + f'you have {E.MAX_OVERSEAS - teams[me]["overseas"]} overseas slot(s) left.')
            if rc and rc["proven"] and rc["team"] != me: chk.append(f'{rc["team"]} released a proven player - ask why before paying up (inferred reasons are in the Release tab).')
            nset = [x for x in pending if x["role"] == p["role"] and x["overseas"] == p["overseas"] and x["id"] > pid and x["rating"] >= p["rating"] - 3][:3]
            if nset: chk.append("Similar later in the order: " + ", ".join(f'{x["name"]} (set {x["set_name"]})' for x in nset) + " - you can wait.")
            if chk: st.markdown(ui.card("✔ Before you raise the paddle", "".join(f'<div style="font-size:.88rem">• {html.escape(c)}</div>' for c in chk)), unsafe_allow_html=True)

        # ---- deeper analysis
        x1, x2, x3 = st.tabs(["🔁 Release & re-buy", "👥 Similar players", "🪂 Backups if unavailable"])
        with x1:
            if not rc: st.write("Not released by any franchise (a fresh name in the pool).")
            else:
                tone = {"good": "go", "mid": "stretch", "low": "stop"}[rc["tone"]]
                st.markdown(f'<div class="verdict {tone}">{html.escape(rc["verdict"])}</div>', unsafe_allow_html=True)
                st.markdown(f"**Released by {rc['team']}.** iplt20.com does not publish release reasons, so these are **inferred** from the squad and his record:")
                st.markdown("\n".join(f"- {r}" for r in rc["inferred"]) or "- No obvious red flag - likely a purse/strategy decision.")
                st.caption(f"{rc['team']}'s fit for him now: {rc['fit_rel']:.0f}/100 · role need {rc['need_rel']:.0%}. Better homes (by fit):")
                st.dataframe(pd.DataFrame([{"Team": f["team"], "Fit": f["fit"], "Role need": f["need"]["score"] * 100, "Ceiling": money(f["ceiling"])} for f in rc["others"]]),
                             hide_index=True, width="stretch", column_config={"Fit": st.column_config.ProgressColumn("Fit", min_value=0, max_value=100, format="%d"),
                                                                              "Role need": st.column_config.ProgressColumn("Role need", min_value=0, max_value=100, format="%d%%")})
        with x2:
            sim = A.similar_players(W, p)
            if not sim: st.write("No 2024-26 record for him in the data, so no style comparison is possible.")
            else: st.dataframe(pd.DataFrame([{"Similar player": n, "Where": w, "Country": c, "Similarity": s * 100} for s, n, w, c in sim]), hide_index=True, width="stretch",
                               column_config={"Similarity": st.column_config.ProgressColumn("Similarity", min_value=0, max_value=100, format="%d%%")})
            st.caption("Cosine similarity of style vectors (strike rate, balls faced, six rate, death share, economy, wickets/4 overs, overs/match).")
        with x3:
            cv = A.cover(W, p)
            st.dataframe(pd.DataFrame([{"Player": c["name"], "Country": c["country"], "Base": money(c["base"]), "Rating": c["rating"], "Record": A.proof_badge(c),
                                        "Worthy backup?": "Yes" if A.worthy(c) else "Unproven"} for c in cv]), hide_index=True, width="stretch")

        # ---- record result
        st.subheader("Record result")
        x, y = st.columns(2)
        buyer = x.selectbox("Sold to", list(teams), index=list(teams).index(pred["buyer"] if pred["buyer"] else me), key=f"buyer_{pid}")
        default = (pred["hammer"] if pred["hammer"] else p["base"]) / 100
        price = int(round(y.number_input("Final price (₹ Cr)", min_value=0.0, value=float(default), step=0.05, format="%.2f", key=f"bid_{pid}") * 100))
        errs = E.validate(teams[buyer], p, price, strict)
        for e in errs: st.error("⛔ " + e)
        if not errs: st.success(f"✅ Legal: {buyer} → {money(teams[buyer]['purse'] - price)} left after this buy")
        why_txt = st.text_area("Reason for this buy (editable, saved to the log)", key=f"why_{pid}_{buyer}", value=" ".join(A.explain(W, p, buyer)[0]))
        b1, b2 = st.columns(2)
        if b1.button("🔨 SOLD", disabled=bool(errs), type="primary"):
            fv = E.fair_value(p)
            ss["fx"] = dict(team=buyer, name=p["name"], price=price, ts=time.time(), vs=f"{price / fv:.2f}× model fair value ({money(E.r5(fv))})")
            ss["last_pid"] = pid; ss.pop("pid", None)          # auto-advance to the next lot in auction order
            db.record_sale(pid, buyer, price, strict, why_txt); st.rerun()
        if b2.button("Unsold"): ss["last_pid"] = pid; ss.pop("pid", None); db.mark_unsold(pid); st.rerun()

# ================================================================== MATCHMAKING
elif page == PAGES[1]:
    st.subheader("Matchmaking")
    m1, m2 = st.columns(2)
    with m1:
        st.markdown(f"#### Best players for **{me}**")
        f1, f2 = st.columns(2)
        kind = f1.selectbox("Type", ["All", "Indian", "Overseas"], key="mm_kind"); role = f2.selectbox("Role", ["All"] + E.ROLES, key="mm_role")
        res = A.best_players_for(W, me, n=60, overseas=None if kind == "All" else kind == "Overseas")
        rows = [{"Player": p["name"], "Role": p["role"], "Country": p["country"], "Rating": p["rating"], "Base": money(p["base"]), "Fit": f["fit"],
                 "Record": A.proof_badge(p), "Pred. hammer": money(A.predict(W, p)["hammer"] or p["base"]), "Likely buyer": A.predict(W, p)["buyer"] or "-"}
                for fit, p, f in res if role in ("All", p["role"])][:25]
        st.dataframe(pd.DataFrame(rows), hide_index=True, width="stretch", column_config={"Fit": st.column_config.ProgressColumn("Fit", min_value=0, max_value=100, format="%d")})
    with m2:
        st.markdown("#### Best teams for a player")
        who = st.selectbox("Player", [p["id"] for p in pending], format_func=lambda i: f"{W.pool_by_id[i]['name']} ({W.pool_by_id[i]['role']})", key="mm_player")
        p = W.pool_by_id[who]; fits = A.all_fits(W, p)
        st.dataframe(pd.DataFrame([{"Team": f["team"], "Fit": f["fit"], "Verdict": f["label"], "Role need": f["need"]["score"] * 100, "Ceiling": money(f["ceiling"]) if f["can"] else "out",
                                    "Closest incumbent": f"{f['twin']['name']} ({f['sim']:.0%})" if f["twin"] else "—"} for f in sorted(fits.values(), key=lambda f: -f["fit"])]),
                     hide_index=True, width="stretch", column_config={"Fit": st.column_config.ProgressColumn("Fit", min_value=0, max_value=100, format="%d"),
                                                                      "Role need": st.column_config.ProgressColumn("Role need", min_value=0, max_value=100, format="%d%%")})

# ================================================================== SQUAD & BACKUPS
elif page == PAGES[2]:
    st.subheader(f"{me}: squad depth, backups and worth")
    bpr = A.budget_plan(W, me, tuple(prio))
    st.markdown("#### Budget plan by role")
    st.dataframe(pd.DataFrame([{"Role": r["role"], "Have": r["have"], "Target": r["target"], "Slots to fill": r["slots"], "Need": r["urgency"] * 100, "Priority": "★" if r["priority"] else "",
                                "Budget (Cr)": r["budget"] / 100, "Per player (Cr)": r["per_player"] / 100} for r in bpr["rows"]] + [{"Role": "Depth / flex", "Have": None, "Target": None, "Slots to fill": bpr["flex"], "Need": None, "Priority": "", "Budget (Cr)": bpr["flex_budget"] / 100, "Per player (Cr)": (bpr["flex_budget"] / bpr["flex"] / 100) if bpr["flex"] else None}]),
                 hide_index=True, width="stretch", column_config={"Need": st.column_config.ProgressColumn("Need", min_value=0, max_value=100, format="%d%%"),
                                                                   "Budget (Cr)": st.column_config.NumberColumn(format="%.2f"), "Per player (Cr)": st.column_config.NumberColumn(format="%.2f")})
    st.caption(f"Free purse {E.cr(bpr['free'])} after a floor of {E.cr(bpr['floor'])} for the {bpr['adds']} slots you still plan to fill (to a squad of {bpr['size']}). Tick 'Priority roles' in the sidebar to shift money to a role" + (" · your captaincy is OPEN, so batting-side roles carry a x1.15 premium." if bpr["capopen"] else "."))
    st.caption("A backup is 'worthy' only with a real record: 10+ IPL games, or 6+ SMAT games, or 15+ T20 games in 2024-26. Otherwise he is flagged Unproven.")
    for r in A.backup_table(W, me):
        need = r["need"]; kind = "bad" if need >= .5 else "warn" if need >= .25 else "good"
        mem = "".join(ui.chip(f'{m["name"]} · {A.proof_badge(m)}' + (" 🩹" if m.get("fragile") else ""), "good" if m["ipl_m"] >= A.PROVEN_IPL else "") for m in r["members"]) or "—"
        bk = "".join(ui.chip(f'{b["name"]} · {b["rating"]} · {badge}', "good" if ok else "warn") for b, badge, ok in r["backups"]) or "—"
        st.markdown(ui.card(f'{r["role"]} · have {r["have"]} / target {r["target"]} · {r["proven"]} proven ' + ui.chip(f"need {need:.0%}", kind),
                            f'<div class="lbl">Current squad</div>{mem}<div class="lbl" style="margin-top:.5rem">Best backups still in the auction (healthy, affordable)</div>{bk}'), unsafe_allow_html=True)

# ================================================================== ALL TEAMS
elif page == PAGES[3]:
    st.subheader("All teams")
    rows = []
    for c, t in teams.items():
        row = {"Team": c, "Purse": t["purse"] / 100, "Squad": t["squad"], "Overseas": t["overseas"], f"To {E.MIN_SQUAD}": max(0, E.MIN_SQUAD - t["squad"]), f"Room to {E.MAX_SQUAD}": E.MAX_SQUAD - t["squad"], "Free purse (Cr)": round(A.budget_plan(W, c)["free"] / 100, 2)}
        for role in E.ROLES: row[f"{role} need"] = A.need_detail(W, c, role)["score"] * 100
        rows.append(row)
    st.dataframe(pd.DataFrame(rows), hide_index=True, width="stretch", column_config={
        "Purse": st.column_config.NumberColumn("Purse (Cr)", format="%.2f"),
        **{f"{r} need": st.column_config.ProgressColumn(f"{r} need", min_value=0, max_value=100, format="%d%%") for r in E.ROLES}})
    st.caption("Need blends the role count gap (50%), proven-depth gap (30%) and injury-prone incumbents (20%). It recalculates after every sale.")
    code = st.selectbox("Squad of", list(teams), index=list(teams).index(me), key="sq_team")
    sq = [r for r in W.squad[code]]
    df = pd.DataFrame([{"id": r["id"], "Name": r["name"], "Role": r["role"], "Overseas": bool(r["overseas"]), "IPL m (24-26)": r["ipl_m"], "T20 m": r["t20_m"], "SMAT m": r["dom_m"],
                        "Record": A.proof_badge(r), "Injury-prone": bool(r["fragile"]), "Note": r["note"] or r["source"]} for r in sq])
    if df.empty: st.info(f"{code} has no players in its squad yet.")
    view = df.drop(columns="id") if not df.empty else df
    ed = st.data_editor(view, hide_index=True, width="stretch", disabled=[c for c in view.columns if c != "Injury-prone"], key=f"sqed_{code}")
    if not df.empty and st.button("Save injury-prone flags"):
        for i, r in enumerate(sq):
            if bool(ed.iloc[i]["Injury-prone"]) != bool(r["fragile"]): db.set_fragile(r["id"], bool(ed.iloc[i]["Injury-prone"]))
        st.rerun()

# ================================================================== PLAYER POOL
elif page == PAGES[4]:
    st.subheader("Player pool")
    a, b, c = st.columns([1, 1, 2])
    grp = a.selectbox("Group", ["Uncapped Indians", "Capped Indians", "Overseas", "All"], key="pool_grp")
    role = b.multiselect("Role", E.ROLES, E.ROLES, key="pool_role"); q = c.text_input("Search name", key="pool_q")
    rows = []
    for p in W.pool:
        if grp == "Uncapped Indians" and not (not p["overseas"] and p["cu"] == "Uncapped"): continue
        if grp == "Capped Indians" and not (not p["overseas"] and p["cu"] != "Uncapped"): continue
        if grp == "Overseas" and not p["overseas"]: continue
        if p["role"] not in role or (q and q.lower() not in p["name"].lower()): continue
        rows.append({"Photo": photos.get(p["name"], fetch=False), "Name": p["name"], "Role": p["role"], "Country": p["country"], "Age": p["age"], "Base": p["base"] / 100,
                     "Rating": p["rating"], "Form": p["form"], "Record": A.proof_badge(p), "2024-26 stats": p["stat_line"], "Released by": W.released_by.get(p["name"], ""), "Status": p["status"]})
    df = pd.DataFrame(rows).sort_values("Rating", ascending=False) if rows else pd.DataFrame()
    st.dataframe(df, hide_index=True, width="stretch", height=620, column_config={
        "Photo": st.column_config.ImageColumn("", width="small"), "Base": st.column_config.NumberColumn("Base (Cr)", format="%.2f"),
        "Rating": st.column_config.ProgressColumn("Rating", min_value=0, max_value=100, format="%d"), "Form": st.column_config.NumberColumn("Form", format="%+d")})
    free = sum(E.MAX_OVERSEAS - t["overseas"] for t in teams.values())
    st.caption(f"Overseas slots left league-wide: {free} · overseas players still pending: {sum(1 for p in pending if p['overseas'])}")

# ================================================================== FITNESS & AVAILABILITY
elif page == PAGES[5]:
    for n in CFG["notes"][:1]: st.info(n)
    rows = []
    for p in sorted([x for x in W.pool if x["inj"] in ("Medium", "High") or x["ashes"] in ("Medium", "High")], key=lambda x: -x["rating"]):
        rows.append({"Player": p["name"], "Country": p["country"], "Role": p["role"], "Age": p["age"], "Fitness risk": p["inj"], "Ashes risk": p["ashes"], "Basis": p["avail_basis"], "Note": p["avail_note"],
                     "Backups": ", ".join(f"{c['name']} ({c['rating']}, {A.proof_badge(c)})" for c in A.cover(W, p))})
    st.dataframe(pd.DataFrame(rows), hide_index=True, width="stretch")
    st.caption("Backups are healthy players only (no injury or Ashes flag, not themselves on-and-off) of the same role and bowling type. 'sourced' = from news; 'general knowledge' = known history, confirm current fitness; 'derived' = rule of thumb (age 38+). Edit availability.csv in the auction folder.")

# ================================================================== FRANCHISE INTEL
elif page == PAGES[6]:
    D = I.data()
    st.subheader("Captaincy watch")
    st.dataframe(pd.DataFrame([{"Team": c, "Captain": r["captain"] or "— vacant —", "Status": r["status"], "In the frame": r["candidates"], "Note": r["note"]} for c, r in D["caps"].items()]), hide_index=True, width="stretch")
    st.caption("Status 'OPEN' = the franchise may pay a premium for a leader. Edit captains.csv in the auction folder as news breaks.")
    st.subheader("Coaching staff")
    st.dataframe(pd.DataFrame([dict(Team=c, Name=s["name"], Role=s["role"], Nationality=s["nationality"], Speciality=s["speciality"], Confidence=s["confidence"]) for c, v in D["staff"].items() for s in v]), hide_index=True, width="stretch")
    st.caption("Staff and roles come from press reports (see the confidence column). Track records come from data/coach_history.csv - each row has a source link and a confidence tag; add rows as you find more.")
    st.subheader("Coach track records (sourced)")
    st.dataframe(pd.DataFrame(D["hist"])[["coach", "org", "role", "period", "player", "evidence", "confidence", "source"]], hide_index=True, width="stretch",
                 column_config={"source": st.column_config.LinkColumn("source", display_text="open")})
    st.subheader("Who would each franchise's staff want most?")
    team_pick = st.selectbox("Franchise", list(teams), index=list(teams).index(me), key="intel_team")
    rows = []
    for p in pending:
        cl = [x for x in I.coach_links(p, team_pick, W) if x[2] != "background"]
        if cl: rows.append({"Player": p["name"], "Role": p["role"], "Country": p["country"], "Rating": p["rating"], "Base": money(p["base"]), "Evidence": cl[0][1], "Type": "coached before" if cl[0][2] == "direct" else "similar players"})
    st.dataframe(pd.DataFrame(rows).sort_values("Rating", ascending=False) if rows else pd.DataFrame(), hide_index=True, width="stretch")

# ================================================================== HOW IT WORKS
elif page == PAGES[7]:
    st.subheader("How it works")
    st.markdown("This is a practice room for the IPL auction. You play one franchise, the app plays the other nine, and after every sale it recalculates what each team needs and can afford. **It never decides for you - it shows you where the money and the competition are.**")
    st.markdown("### Quick start (5 steps)")
    st.markdown("""
1. **Pick your team** in the left bar (top box). The whole app turns into that team's colours.
2. **Open 🔨 Room.** The player on the block is shown with a photo, stats, and a *recommended maximum bid* for you.
3. **Watch the green / amber / red verdict.** Green = good value for you. Amber = a stretch. Red = let him go (too expensive, no need, or it breaks your squad rules).
4. **When the hammer falls,** pick the winning team, type the price, press *Sold*. A short 5-second celebration plays, and every team's purse, squad and need updates.
5. **Move on** with *Next player*, *Next set*, or search a name. Made a mistake? Go to 📜 Log and press *Undo last sale*, or *Reset mock auction* in the left bar to start again from scratch.
""")
    st.markdown("### What each page is for")
    st.markdown("""
- **🔨 Room** - the live auction desk: the player on the block, what each team will probably pay, who will push the price up, and your plan.
- **🧩 Matchmaking** - two views: which teams suit one player best, and which players suit your team best.
- **🛡 Squad** - your current players, gaps by role, and backups.
- **📊 Teams** - every team's purse, squad size and overseas slots side by side.
- **🇮🇳 Pool** - everyone still unsold, filterable.
- **🩺 Fitness & availability** - players with injury or Ashes-clash worries, and healthy replacements for each.
- **🏟 Franchise intel** - coaching staff, captains, home grounds and what each team is likely to want.
- **📜 Log** - every sale in order, with an undo.
""")
    st.markdown("### What the numbers mean")
    st.markdown("""
- **Model value (fair value):** what a player is "worth" from his base price, his rating (past form and skill), and how scarce his type is. A rough guide, not a fact.
- **Price level (× model value)** (left bar): how the room is behaving. 1.00× means teams pay what the model expects. 0.60× = bidding is cheap, 1.30× = hot. It follows the real sales by itself (tick-box in the left bar) and is damped for the first few sales so one odd sale can't swing everything. Untick it to set it yourself.
- **Maximum bid (ceiling) per team:** the most that team will sensibly pay = model value x price level x how much it needs that role x how scarce that type is, capped by what its purse can safely spend.
- **Need:** how badly a team lacks that kind of player (a team with 0 keepers needs one far more than a team with 3).
- **Fit:** one 0-100 score for "how well does this player suit this team", mixing need, quality, playing style, continuity, affordability, free slots and coach/captain/ground links. The weights are listed below.
- **Budget plan:** your purse is divided by role. First the minimum base price for every empty slot (so you can always finish a legal squad), then the rest in proportion to how many slots you have, what a good player of that role costs, and how much you need the role.
- **Proven / Unproven backup:** a backup is only called proven with enough games (10+ IPL, 6+ domestic, or 15+ T20 since 2024). Otherwise he is flagged unproven.
- **Coach, skills and pitch panel (Room page):** for the selected player only - which current staff members shared a team with him or coached similar players, what he is unusually good or poor at (compared with all players in the data), and how he performs on high-scoring versus low-scoring grounds.
""")
    st.markdown("### How the backend works (plain version)")
    st.markdown(f"""
1. **Data in:** player lists, squads, purses and releases come from small CSV files in the auction's folder. Match statistics come from **Cricsheet**, a free archive of ball-by-ball scorecards (IPL, T20 internationals, Syed Mushtaq Ali and other leagues). A script (`build_stats.py`) turns those into one summary file.
2. **Matching:** each auction player's name is matched to the stats file (name fixes go in `name_overrides.csv`). Players with no match simply show less detail.
3. **Database:** every sale you enter is saved in a small SQLite database file, so purses and squads survive a refresh. Reset wipes it back to the starting position and numbering restarts at #1.
4. **Recalculate after every sale:** the app rebuilds each team's needs, purse and ceilings, and the price level from the sales so far.
5. **Rules, not a crystal ball:** the tips come from transparent rules and comparisons - for example "find players with a similar style" (a similarity score on batting and bowling numbers) and "how short is this team in this role". The app does **not** learn from past auctions, and the Fit score is an index, not the probability that a team wins the player.
6. **Coach and pitch facts:** some come from named news reports (labelled *sourced*), some from general knowledge (labelled *verify*). Always double-check before relying on them. Bowling speed is not available in open data.
""")
    st.markdown("**Fit score weights** - " + ", ".join(f"{k} {v:.0%}" for k, v in A.W_FIT.items()))
    st.markdown("### Data limits to keep in mind")
    st.markdown("""
- Squads, trades and releases follow reported iplt20.com team pages; late changes live in `adjustments.csv` (listed below).
- Cricsheet has only part of the domestic matches, so some uncapped players have thin or no data.
- Team and ground records cover roughly 2024 onwards in the files you built, so older shared-team history relies on the staff history file.
- Photos come from Wikimedia where available; put any URL in `data/player_images.csv` to override.
- The IPL does not publish why a player was released; reasons shown are inferred and labelled so.
""")
    for n in CFG["notes"][1:]: st.markdown("- **Late change:** " + n)
    if S:
        un = [p["name"] for p in W.pool if not p["has_stats"]]
        st.caption(f"{len(un)} pool players have no record in the loaded data. Fix names in data/name_overrides.csv; see data/stats_match_review.csv.")

# ================================================================== LOG
else:
    log = db.sales_log()
    if log.empty: st.write("No sales yet.")
    else:
        spend = log.groupby("team")["price"].agg(["count", "sum"]).reset_index()
        spend["Spent (Cr)"] = spend["sum"] / 100
        st.dataframe(spend[["team", "count", "Spent (Cr)"]].rename(columns={"team": "Team", "count": "Players bought"}), hide_index=True, width="stretch")
        log = log.sort_values("id").reset_index(drop=True); log.insert(0, "#", range(1, len(log) + 1)); log = log.drop(columns="id").iloc[::-1]
        log["price"] = log["price"].map(E.cr); st.dataframe(log, hide_index=True, width="stretch")
        if st.button("↩ Undo last sale"):
            u = db.undo_last(); ss.pop("fx", None); st.toast(f"Reverted {u['name']}"); st.rerun()
