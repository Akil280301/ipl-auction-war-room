"""Empirical-Bayes 'true talent' estimates (partial pooling / shrinkage).

Problem: a player with 40 balls and a strike rate of 190 is not a 190 player; one with 1,500 balls at 140 almost certainly is a 140 player.
Method (method-of-moments empirical Bayes, the same idea as James-Stein / Efron-Morris):
    observed rate x_i = events_i / trials_i,   sampling variance  s2 / n_i
    between-player variance  tau2 = Var(x) - mean(s2 / n_i)       (estimated from every player in the data)
    shrinkage weight         w_i  = tau2 / (tau2 + s2 / n_i)       (-> 1 with lots of data, -> 0 with little)
    posterior mean           mu + w_i (x_i - mu),   posterior variance  w_i * s2 / n_i
Rates handled: runs per ball, dismissals per ball (batting); runs per ball, wickets per ball (bowling).  s2 for Bernoulli events is p(1-p);
for runs per ball it is the variance of runs off one ball (about 3.0 in T20, an assumption stated here, not fitted).
The result is a quality index per player, turned into a rating adjustment of at most +/-6 points, so thin records move the rating very little.
"""
import numpy as np

SIGMA2_RUNS = 3.0      # variance of runs scored/conceded off a single T20 ball (approximation)
MIN_N = 30             # balls needed for a player to help estimate the population


def _shrink(x, n, s2, mu, tau2):
    w = tau2 / (tau2 + s2 / np.maximum(n, 1)); post = mu + w * (x - mu); sd = np.sqrt(w * s2 / np.maximum(n, 1))
    return post, sd, w


def _population(x, n, s2_fn):
    m = n >= MIN_N
    if m.sum() < 30: return None
    xm, nm = x[m], n[m]; mu = float(np.average(xm, weights=nm)); s2 = s2_fn(mu)
    tau2 = max(float(np.var(xm)) - float(np.mean(s2 / nm)), 1e-6)
    return dict(mu=mu, s2=s2, tau2=tau2)


def fit(S):
    """Estimate population parameters from every player in the stats file. Cached on S."""
    if S is None: return None
    if "talent_fit" in S: return S["talent_fit"]
    rows = [d["tot"] for d in S["idx"].values()]
    g = lambda k: np.array([float(t[k]) for t in rows])
    bb, br, bo = g("bat_balls"), g("bat_runs"), g("outs"); wb = g("overs_bowled") * 6; wr, ww = g("bowl_runs"), g("wkts")
    bern = lambda mu: mu * (1 - mu)
    F = dict(bat_rpb=_population(br / np.maximum(bb, 1), bb, lambda mu: SIGMA2_RUNS), bat_out=_population(bo / np.maximum(bb, 1), bb, bern),
             bowl_rpb=_population(wr / np.maximum(wb, 1), wb, lambda mu: SIGMA2_RUNS), bowl_wk=_population(ww / np.maximum(wb, 1), wb, bern))
    S["talent_fit"] = F
    return F


def estimate(S, pid, role):
    """-> dict(adj, lines, bat, bowl). adj = rating points (-6..+6); lines = plain-English evidence for the UI."""
    out = dict(adj=0, lines=[], bat=None, bowl=None)
    F = fit(S) if S else None
    if not F or pid is None or pid not in S["idx"]: return out
    t = S["idx"][pid]["tot"]; q = []
    n = float(t["bat_balls"])
    if n >= 20 and F["bat_rpb"] and F["bat_out"]:
        P = F["bat_rpb"]; post, sd, w = _shrink(t["bat_runs"] / n, n, P["s2"], P["mu"], P["tau2"]); O = F["bat_out"]
        po, _, _ = _shrink(t["outs"] / n, n, O["s2"], O["mu"], O["tau2"])
        zq = (post - P["mu"]) / np.sqrt(P["tau2"]) - 0.6 * (po - O["mu"]) / np.sqrt(O["tau2"])
        out["bat"] = dict(raw_sr=100 * t["bat_runs"] / n, sr=100 * float(post), sd=100 * float(sd), balls=int(n), w=float(w), pop_sr=100 * P["mu"])
        if role != "BOWL": q.append((float(zq), 1.0))
        out["lines"].append(f"Batting: raw strike rate {out['bat']['raw_sr']:.0f} over {int(n)} balls → estimated true level {out['bat']['sr']:.0f} (±{out['bat']['sd']:.0f}); "
                            f"{'record is long enough to trust' if w >= .7 else 'short record, so pulled towards the average ' + format(100 * P['mu'], '.0f')}.")
    m = float(t["overs_bowled"]) * 6
    if m >= 24 and F["bowl_rpb"] and F["bowl_wk"]:
        P = F["bowl_rpb"]; post, sd, w = _shrink(t["bowl_runs"] / m, m, P["s2"], P["mu"], P["tau2"]); K = F["bowl_wk"]
        pk, _, _ = _shrink(t["wkts"] / m, m, K["s2"], K["mu"], K["tau2"])
        zq = -(post - P["mu"]) / np.sqrt(P["tau2"]) + 0.6 * (pk - K["mu"]) / np.sqrt(K["tau2"])
        out["bowl"] = dict(raw_econ=6 * t["bowl_runs"] / m, econ=6 * float(post), sd=6 * float(sd), overs=m / 6, w=float(w), pop_econ=6 * P["mu"])
        if role != "BAT" and role != "WK": q.append((float(zq), 1.0))
        out["lines"].append(f"Bowling: raw economy {out['bowl']['raw_econ']:.1f} over {m / 6:.0f} overs → estimated true economy {out['bowl']['econ']:.1f} (±{out['bowl']['sd']:.1f}); "
                            f"{'record is long enough to trust' if w >= .7 else 'short record, so pulled towards the average ' + format(6 * P['mu'], '.1f')}.")
    if q:
        z = sum(a * b for a, b in q) / sum(b for _, b in q); conf = max((out["bat"] or {}).get("w", 0), (out["bowl"] or {}).get("w", 0))
        out["adj"] = int(round(float(np.clip(3.0 * z, -6, 6))))
    return out
