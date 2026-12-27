"""Decision models for the auction room. Three parts:

1. simulate_auction() - Monte Carlo of an ascending-bid auction: price distribution, who wins, and your win chance at any stop limit.
2. xi_impact()    - optimisation (integer programming) picks a team's best playing XI under cricket rules (keeper, batters, bowlers, max overseas),
                    then re-solves WITH the candidate. The difference answers: would he play, who does he replace, how much better does the XI get?
3. PriceModel     - supervised ML (gradient boosting) learns hammer prices from REAL recorded auctions (data/training_sales.csv, exported from the Log page),
                    cross-validated against the rule-based fair value so you can see whether it is actually better. It stays OFF until you give it data.
Nothing here is trained on data we do not have: until you load real results, parts 1-2 are the live models and the price model reports 'no data'.
"""
import os
import numpy as np, pandas as pd
import engine as E, stats

TRAIN_CSV = os.path.join("data", "training_sales.csv")
XI_RULES = dict(size=11, wk=1, bat=3, bowl_like=5, max_overseas=4)          # keeper, 3+ pure batters, 5+ bowling options (BOWL or AR), <=4 overseas


# ----------------------------------------------------------------- 1. auction simulation (Monte Carlo, English auction)
SIGMA = 0.18      # how far bidders' private valuations scatter around the model's team ceiling (+/-18%). An assumption: calibrate it once you have real results.


def simulate_auction(fits, p, me, my_stop, n=5000, sigma=SIGMA, seed=11):
    """Ascending-bid auction. Each rival team t values the player at V_t = ceiling_t * exp(N(-s^2/2, s)) (private valuation, unknown to everyone else).
    Bidding stops when the second-highest valuation is reached, so price = second-highest valuation (+1 tick) and the highest valuation wins.
    We simulate it n times and read off: the price distribution, who wins, and my chance of winning at any stop limit (I win iff every rival's V is below it).
    -> dict(p10, p50, p90, win_at(stop), curve=[(stop, prob)], rivals=[(team, prob_wins_if_I_stop_at_my_limit)], exp_price_if_win)"""
    rng = np.random.default_rng(seed)
    rv = [(t, f["ceiling"]) for t, f in fits.items() if t != me and f["can"] and f["ceiling"] > 0]
    if not rv: return None
    teams = [t for t, _ in rv]; mu = np.array([c for _, c in rv], float)
    V = mu * np.exp(rng.normal(-sigma ** 2 / 2, sigma, size=(n, len(rv))))
    top = V.max(axis=1); who = V.argmax(axis=1); tick = E.TICK; base = p["base"]
    price_if_lose = np.maximum(top, base)                                  # what the winning rival pays if I am out
    pay = lambda stop: np.maximum(np.where(top < stop, top + tick, 0), base)
    win = top + tick <= my_stop                                            # I stay in until the top rival drops out
    curve = [(E.r5(my_stop * k), float(np.mean(top + tick <= my_stop * k))) for k in (0.6, 0.8, 1.0, 1.2, 1.4)]
    wl = np.bincount(who[~win], minlength=len(teams)) / max((~win).sum(), 1)
    return dict(p10=float(np.percentile(top, 10)), p50=float(np.percentile(top, 50)), p90=float(np.percentile(top, 90)), win=float(win.mean()),
                exp_price_if_win=float(np.mean(top[win] + tick)) if win.any() else None, curve=curve, n=n, sigma=sigma,
                rivals=sorted(zip(teams, wl), key=lambda x: -x[1])[:4], price_if_lose=float(np.median(price_if_lose)))


# ----------------------------------------------------------------- 2. playing-XI optimiser (integer programming)
def squad_strength(r):
    """Squad rows carry no auction rating, so estimate one on the same 0-100 scale from games played and recent form (an estimate, shown as such)."""
    games = r.get("ipl_m", 0) + 0.5 * r.get("t20_m", 0)
    return float(np.clip(42 + 36 * min(1.0, games / 45) + 2.0 * (r.get("form") or 0), 30, 92))


def _best_xi(members):
    """members: [dict(name, role, overseas, strength)] -> (list chosen, total strength). Integer program: maximise strength s.t. XI rules."""
    from scipy.optimize import milp, LinearConstraint, Bounds
    n = len(members)
    if n < XI_RULES["size"]: return members, sum(m["strength"] for m in members)
    c = -np.array([m["strength"] for m in members]); A, lo, hi = [], [], []

    def con(vec, a, b): A.append(vec); lo.append(a); hi.append(b)
    con(np.ones(n), XI_RULES["size"], XI_RULES["size"])
    con(np.array([m["role"] == "WK" for m in members], float), XI_RULES["wk"], 3)
    con(np.array([m["role"] in ("BAT", "WK") for m in members], float), XI_RULES["bat"] + XI_RULES["wk"], 11)
    con(np.array([m["role"] in ("BOWL", "AR") for m in members], float), XI_RULES["bowl_like"], 11)
    con(np.array([m["role"] == "BOWL" for m in members], float), 3, 11)
    con(np.array([m["overseas"] for m in members], float), 0, XI_RULES["max_overseas"])
    res = milp(c, constraints=LinearConstraint(np.array(A), lo, hi), integrality=np.ones(n), bounds=Bounds(0, 1))
    if not res.success: return sorted(members, key=lambda m: -m["strength"])[:11], 0.0
    pick = [m for m, x in zip(members, res.x) if x > .5]
    return pick, sum(m["strength"] for m in pick)


def xi_impact(W, p, code):
    """Would `p` get into `code`'s best XI? -> dict(plays, delta, displaces, xi_before, xi_after, role_slot, bench_note)."""
    key = ("xi", p["id"], code, tuple(sorted(r["name"] for r in W.squad[code])))
    if key in W._cache: return W._cache[key]
    base = [dict(name=r["name"], role=r["role"], overseas=int(r["overseas"]), strength=squad_strength(r)) for r in W.squad[code]]
    cand = dict(name=p["name"], role=p["role"], overseas=int(p["overseas"]), strength=float(p["rating"]))
    xb, sb = _best_xi(base); xa, sa = _best_xi(base + [cand])
    plays = any(m["name"] == p["name"] for m in xa)
    left = {m["name"] for m in xb} - {m["name"] for m in xa}
    same = sorted([m for m in base if m["role"] == p["role"]], key=lambda m: -m["strength"])
    pos = 1 + sum(1 for m in same if m["strength"] > cand["strength"])
    out = dict(plays=plays, delta=round(sa - sb, 1), displaces=sorted(left), xi_before=round(sb, 1), xi_after=round(sa, 1), rank_in_role=pos, role_count=len(same) + 1,
               in_xi_before=[m["name"] for m in xb])
    W._cache[key] = out
    return out


def bid_purpose(W, p, code, fit):
    """One plain-language answer to 'why would I bid for him?' from the XI model, need and value. -> (purpose, tone, reasons[])."""
    x = xi_impact(W, p, code); nd = fit["need"]; fv = E.fair_value(p); reasons = []
    if x["plays"]:
        reasons.append(f"He would make {code}'s best XI" + (f", replacing {', '.join(x['displaces'])}" if x["displaces"] else "") + f" (XI strength {x['delta']:+.1f}).")
    else:
        reasons.append(f"He would not get into {code}'s best XI today (ranks {x['rank_in_role']} of {x['role_count']} {p['role']}s).")
    if nd["score"] >= .5: reasons.append(f"{code} is short in {p['role']} ({nd['have']} vs target {nd['target']}).")
    if x["plays"] and x["delta"] >= 6: return "Starter upgrade - worth a real bid", "go", reasons
    if x["plays"] and nd["score"] >= .5: return "Fills a needed starting slot", "go", reasons
    if x["plays"]: return "Marginal upgrade - bid only near base value", "stretch", reasons
    if nd["score"] >= .5 or nd["fragile"]: return "Depth / injury cover - cheap insurance only", "stretch", reasons
    return "Not needed - let him go (or only a base-price punt)", "stop", reasons


# ----------------------------------------------------------------- 3. supervised price model (needs real results)
FEATURES = ["base", "rating", "overseas", "role_BAT", "role_WK", "role_AR", "role_BOWL", "age", "ipl_m", "t20_m", "form", "heat"]


def training_frame(W):
    """Rows for every recorded sale: features known BEFORE the hammer + the price. Export from the Log page, append real auctions, then train."""
    rows = []
    for s in W.sales:
        p = W.pool_by_id.get(s["player_id"]);
        if not p: continue
        rows.append(dict(player=p["name"], team=s["team"], price=s["price"], base=p["base"], rating=p["rating"], overseas=int(p["overseas"]), role=p["role"], age=p.get("age") or 28,
                         ipl_m=p.get("ipl_m", 0), t20_m=p.get("t20_m", 0), form=p.get("form") or 0, heat=W.heat, fair_value=E.fair_value(p)))
    return pd.DataFrame(rows)


def _X(df):
    X = pd.DataFrame({"base": df["base"], "rating": df["rating"], "overseas": df["overseas"], "age": df["age"].fillna(28), "ipl_m": df["ipl_m"], "t20_m": df["t20_m"],
                      "form": df["form"].fillna(0), "heat": df.get("heat", 1.0)})
    for r in ("BAT", "WK", "AR", "BOWL"): X["role_" + r] = (df["role"] == r).astype(int)
    return X[FEATURES]


def train_price_model(df, min_rows=40):
    """-> dict(ok, n, mae_model, mae_rule, model). Cross-validated, so the numbers are honest. Predicts log(price/base)."""
    if df is None or len(df) < min_rows: return dict(ok=False, n=0 if df is None else len(df), msg=f"Need at least {min_rows} recorded sales (have {0 if df is None else len(df)}).")
    from sklearn.ensemble import GradientBoostingRegressor
    from sklearn.model_selection import KFold, cross_val_predict
    X = _X(df); y = np.log(df["price"] / df["base"].clip(lower=1))
    gb = GradientBoostingRegressor(n_estimators=150, max_depth=2, learning_rate=.05, subsample=.8, random_state=3)
    cv = KFold(5, shuffle=True, random_state=3); pred = np.exp(cross_val_predict(gb, X, y, cv=cv)) * df["base"]
    rule = df.get("fair_value", df["base"].map(lambda b: b))
    mae_m = float(np.mean(np.abs(pred - df["price"]))); mae_r = float(np.mean(np.abs(rule - df["price"])))
    gb.fit(X, y)
    return dict(ok=True, n=len(df), mae_model=mae_m, mae_rule=mae_r, better=mae_m < mae_r, model=gb,
                importance=sorted(zip(FEATURES, gb.feature_importances_), key=lambda t: -t[1])[:5])
