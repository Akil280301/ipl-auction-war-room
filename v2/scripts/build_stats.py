"""
build_stats.py - download open ball-by-ball data from Cricsheet and build
per-player, per-season T20 stats CSVs for the auction dashboard.

Usage (from the project folder, Windows or Linux):
    python scripts/build_stats.py                       # SMAT + IPL + internationals, 2024-2026
    python scripts/build_stats.py --from-year 2024 --comps smat ipl t20i
    python scripts/build_stats.py --local-dir path\\to\\unzipped_json   # skip download

Outputs (in data/):
    player_season_stats.csv   one row per player x competition x season
    player_t20_recent.csv     one row per player, all selected comps combined (2024+)
Only needs: requests  (already in requirements.txt)
"""
import argparse, csv, io, json, os, re, sys, zipfile
from collections import defaultdict

BASE = "https://cricsheet.org/downloads/"
REFRESH = False
# keyword -> candidate zip file names (first one that downloads wins)
COMPS = {
    "smat": ["sma_male_json.zip", "sma_json.zip"],
    "ipl":  ["ipl_male_json.zip", "ipl_json.zip"],
    "t20i": ["t20s_male_json.zip", "t20s_json.zip"],
    "bbl":  ["bbl_male_json.zip", "bbl_json.zip"],
    "psl":  ["psl_male_json.zip", "psl_json.zip"],
    "sa20": ["sat_male_json.zip", "sat_json.zip"],
    "ilt20": ["ilt_male_json.zip", "ilt_json.zip"],
    "mlc":  ["mlc_male_json.zip", "mlc_json.zip"],
    "cpl":  ["cpl_male_json.zip", "cpl_json.zip"],
    "lpl":  ["lpl_json.zip"],
    "hundred": ["hnd_male_json.zip"],
    "blast": ["ntb_male_json.zip", "ntb_json.zip"],
}


def download(comp, outdir):
    import requests
    os.makedirs(outdir, exist_ok=True)
    # 1) try to discover the real link on the downloads page
    cands = list(COMPS[comp])
    if not REFRESH:                                   # reuse a zip downloaded earlier (use --refresh to re-download)
        for name in dict.fromkeys(cands):
            p = os.path.join(outdir, name)
            if os.path.exists(p) and os.path.getsize(p) > 1000:
                print(f"  using cached {name}"); return p
    try:
        html = requests.get(BASE, timeout=60).text
        found = re.findall(r'href="(?:/downloads/)?([A-Za-z0-9_]+_json\.zip)"', html)
        print(f"  (downloads page lists {len(found)} json zips)")
        key = comp.replace("t20i", "t20s")
    except Exception as e:
        print("  could not read downloads page:", e)
    for name in dict.fromkeys(cands):
        try:
            r = requests.get(BASE + name, timeout=300)
            if r.status_code == 200 and r.content[:2] == b"PK":
                path = os.path.join(outdir, name)
                open(path, "wb").write(r.content)
                print(f"  downloaded {name} ({len(r.content)//1024} KB)")
                return path
        except Exception as e:
            print("  failed", name, e)
    print(f"  !! could not download '{comp}'. Download manually from {BASE} and use --local-dir")
    return None


def iter_matches(path):
    """yield match dicts from a zip or a folder of .json files"""
    if os.path.isdir(path):
        for root, _, files in os.walk(path):
            for f in files:
                if f.endswith(".json"):
                    try:
                        yield json.load(open(os.path.join(root, f), encoding="utf-8"))
                    except Exception:
                        pass
    else:
        with zipfile.ZipFile(path) as z:
            for n in z.namelist():
                if n.endswith(".json"):
                    try:
                        yield json.loads(z.read(n))
                    except Exception:
                        pass


def new_row():
    return defaultdict(float)


def process(match, comp, rows, min_year):
    info = match.get("info", {})
    dates = info.get("dates") or []
    if not dates or int(dates[0][:4]) < min_year:
        return
    if info.get("gender", "male") != "male":
        return
    season = str(info.get("season", dates[0][:4]))
    venue = (info.get("venue") or "").strip()
    inn_tot = []
    reg = info.get("registry", {}).get("people", {})
    played = set()
    for team, plist in info.get("players", {}).items():
        played.update(plist)

    def R(name):
        pid = reg.get(name, name)
        r = rows[(pid, comp, season)]
        r["_name"] = name  # stored as float-compatible? handled below
        return r

    names = {}
    for inn in match.get("innings", []):
        if inn.get("super_over"):
            continue
        tot_now = 0
        for ov in inn.get("overs", []):
            o = ov["over"]
            for d in ov["deliveries"]:
                b, bw = d["batter"], d["bowler"]
                ex = d.get("extras", {})
                wide, nb = "wides" in ex, "noballs" in ex
                runs_b = d["runs"]["batter"]
                total = d["runs"]["total"]; tot_now += total
                bat = rows[(reg.get(b, b), comp, season)]
                names[(reg.get(b, b), comp, season)] = b
                bat["bat_runs"] += runs_b
                if venue:
                    vb = VEN[(reg.get(b, b), venue)]; vb["bat_runs"] += runs_b; vb["bat_balls"] += 0 if wide else 1; VNAME[reg.get(b, b)] = b
                if not wide:
                    bat["bat_balls"] += 1
                if runs_b == 4: bat["fours"] += 1
                if runs_b == 6: bat["sixes"] += 1
                if o >= 15 and not wide:
                    bat["death_bat_runs"] += runs_b
                    bat["death_bat_balls"] += 1
                if o < 6 and not wide:
                    bat["pp_bat_runs"] += runs_b
                    bat["pp_bat_balls"] += 1
                bowl = rows[(reg.get(bw, bw), comp, season)]
                names[(reg.get(bw, bw), comp, season)] = bw
                # bowler is charged runs except byes/legbyes
                conceded = total - ex.get("byes", 0) - ex.get("legbyes", 0)
                bowl["bowl_runs"] += conceded
                if venue:
                    vw = VEN[(reg.get(bw, bw), venue)]; vw["bowl_runs"] += conceded; vw["bowl_balls"] += 0 if (wide or nb) else 1; VNAME[reg.get(bw, bw)] = bw
                if not wide and not nb:
                    bowl["bowl_balls"] += 1
                    if total == 0: bowl["dots"] += 1
                if o < 6:
                    bowl["pp_runs"] += conceded
                    if not wide and not nb: bowl["pp_balls"] += 1
                if o >= 15:
                    bowl["death_runs"] += conceded
                    if not wide and not nb: bowl["death_balls"] += 1
                for w in d.get("wickets", []):
                    po = rows[(reg.get(w["player_out"], w["player_out"]), comp, season)]
                    names[(reg.get(w["player_out"], w["player_out"]), comp, season)] = w["player_out"]
                    po["outs"] += 1
                    if venue: VEN[(reg.get(w["player_out"], w["player_out"]), venue)]["outs"] += 1
                    if w["kind"] not in ("run out", "retired hurt", "retired out",
                                         "obstructing the field"):
                        bowl["wkts"] += 1
                        if venue: VEN[(reg.get(bw, bw), venue)]["wkts"] += 1
                        if o >= 15: bowl["death_wkts"] += 1
                        if o < 6: bowl["pp_wkts"] += 1
        inn_tot.append(tot_now)
    if venue and inn_tot:
        VTOT[venue].append(inn_tot[0])
    team_of = {n: t for t, pl in info.get("players", {}).items() for n in pl}
    for name in played:
        pid = reg.get(name, name)
        if venue: VEN[(pid, venue)]["matches"] += 1; VNAME[pid] = name
        rows[(pid, comp, season)]["matches"] += 1
        names[(pid, comp, season)] = name
        TEAMS[(pid, comp, season)] = team_of.get(name, "")
    for k, n in names.items():
        rows[k]["_dummy"] = 0
        NAMES[k] = n


NAMES = {}
VEN = defaultdict(new_row)      # (player_id, venue) -> batting/bowling totals at that ground
VNAME = {}
VTOT = defaultdict(list)        # venue -> first-innings totals
TEAMS = {}


def finish(key, r):
    div = lambda a, b, m=1: round(a / b * m, 2) if b else ""
    out = {
        "player_id": key[0], "player": NAMES.get(key, ""), "comp": key[1], "season": key[2],
        "team": TEAMS.get(key, ""),
        "matches": int(r["matches"]),
        "bat_runs": int(r["bat_runs"]), "bat_balls": int(r["bat_balls"]), "outs": int(r["outs"]),
        "bat_avg": div(r["bat_runs"], r["outs"]),
        "bat_sr": div(r["bat_runs"], r["bat_balls"], 100),
        "fours": int(r["fours"]), "sixes": int(r["sixes"]),
        "pp_bat_sr": div(r["pp_bat_runs"], r["pp_bat_balls"], 100),
        "death_bat_sr": div(r["death_bat_runs"], r["death_bat_balls"], 100),
        "death_bat_balls": int(r["death_bat_balls"]),
        "overs_bowled": div(r["bowl_balls"], 6),
        "bowl_runs": int(r["bowl_runs"]), "wkts": int(r["wkts"]),
        "econ": div(r["bowl_runs"], r["bowl_balls"], 6),
        "bowl_avg": div(r["bowl_runs"], r["wkts"]),
        "bowl_sr": div(r["bowl_balls"], r["wkts"]),
        "dot_pct": div(r["dots"], r["bowl_balls"], 100),
        "pp_econ": div(r["pp_runs"], r["pp_balls"], 6), "pp_wkts": int(r["pp_wkts"]),
        "death_econ": div(r["death_runs"], r["death_balls"], 6), "death_wkts": int(r["death_wkts"]),
        # raw counts (let the app compute skill percentiles and sample sizes)
        "pp_bat_runs": int(r["pp_bat_runs"]), "pp_bat_balls": int(r["pp_bat_balls"]), "death_bat_runs": int(r["death_bat_runs"]),
        "bowl_balls": int(r["bowl_balls"]), "dots": int(r["dots"]), "pp_runs": int(r["pp_runs"]), "pp_balls": int(r["pp_balls"]),
        "death_runs": int(r["death_runs"]), "death_balls": int(r["death_balls"]),
    }
    return out


def write_venues(out):
    """Ground-by-ground records + a pitch-type tag per venue (from average first-innings score, 2024+ matches in the chosen competitions)."""
    import statistics
    prof = []
    for v, t in VTOT.items():
        prof.append(dict(venue=v, matches=len(t), avg_first_inns=round(sum(t) / len(t), 1)))
    big = sorted(p["avg_first_inns"] for p in prof if p["matches"] >= 5)
    if len(big) >= 8:
        lo, hi = big[len(big) // 4], big[(3 * len(big)) // 4]
    else:
        lo, hi = 150, 175
    for p in prof:
        p["pitch"] = "unrated (few matches)" if p["matches"] < 5 else "high-scoring" if p["avg_first_inns"] >= hi else "low-scoring / slow" if p["avg_first_inns"] <= lo else "balanced"
    prof.sort(key=lambda p: -p["matches"])
    f1 = os.path.join(out, "venue_profile.csv")
    with open(f1, "w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=["venue", "matches", "avg_first_inns", "pitch"]); w.writeheader(); w.writerows(prof)
    print("wrote", f1, len(prof), "venues (high-scoring >=", hi, ", low-scoring <=", lo, ")")
    rows = []
    for (pid, v), r in VEN.items():
        if r["matches"] > 0:
            rows.append(dict(player_id=pid, player=VNAME.get(pid, ""), venue=v, matches=int(r["matches"]), bat_runs=int(r["bat_runs"]), bat_balls=int(r["bat_balls"]),
                             outs=int(r["outs"]), bowl_runs=int(r["bowl_runs"]), bowl_balls=int(r["bowl_balls"]), wkts=int(r["wkts"])))
    rows.sort(key=lambda x: (x["player"], x["venue"]))
    f2 = os.path.join(out, "player_venue_stats.csv")
    with open(f2, "w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=list(rows[0].keys())); w.writeheader(); w.writerows(rows)
    print("wrote", f2, len(rows), "rows")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--comps", nargs="+", default=["smat", "ipl", "t20i"], choices=list(COMPS))
    ap.add_argument("--from-year", type=int, default=2024)
    ap.add_argument("--cache", default="cricsheet_cache")
    ap.add_argument("--local-dir", help="folder with already-downloaded zips or unzipped json (named by comp, e.g. smat/)")
    ap.add_argument("--out", default="data")
    ap.add_argument("--refresh", action="store_true", help="re-download zips even if they are already in the cache folder")
    a = ap.parse_args()
    global REFRESH; REFRESH = a.refresh

    rows = defaultdict(new_row)
    for comp in a.comps:
        print(f"[{comp}]")
        path = None
        if a.local_dir:
            cand = os.path.join(a.local_dir, comp)
            path = cand if os.path.exists(cand) else a.local_dir
        else:
            path = download(comp, a.cache)
        if not path:
            continue
        n = 0
        for m in iter_matches(path):
            before = len(NAMES)
            process(m, comp, rows, a.from_year)
            n += 1
        print(f"  scanned {n} matches")

    os.makedirs(a.out, exist_ok=True)
    out_rows = [finish(k, r) for k, r in rows.items() if r["matches"] > 0]
    out_rows.sort(key=lambda x: (x["player"], x["season"], x["comp"]))
    if not out_rows:
        sys.exit("No rows produced - check downloads / --from-year")
    p1 = os.path.join(a.out, "player_season_stats.csv")
    with open(p1, "w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=list(out_rows[0].keys()))
        w.writeheader(); w.writerows(out_rows)
    print("wrote", p1, len(out_rows), "rows")

    # combined recent view per player
    agg = defaultdict(new_row)
    for k, r in rows.items():
        if r["matches"] > 0:
            a_ = agg[(k[0], "all", "recent")]
            NAMES[(k[0], "all", "recent")] = NAMES.get(k, "")
            for kk, v in r.items():
                if not kk.startswith("_"):
                    a_[kk] += v
    comb = [finish(k, r) for k, r in agg.items()]
    for c in comb:
        c.pop("comp"); c.pop("season"); c.pop("team")
    comb.sort(key=lambda x: x["player"])
    p2 = os.path.join(a.out, "player_t20_recent.csv")
    with open(p2, "w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=list(comb[0].keys()))
        w.writeheader(); w.writerows(comb)
    print("wrote", p2, len(comb), "rows")
    write_venues(a.out)


if __name__ == "__main__":
    main()
