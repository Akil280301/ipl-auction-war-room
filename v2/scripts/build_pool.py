"""Rebuild the active auction's pool.csv from the official PDF + data/smat_2026_27.csv.
Usage: python scripts/build_pool.py path/to/TATA_IPL_2027_Auction_List.pdf   (needs poppler's pdftotext)"""
import os, sys
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import config
AUC = config.get()['dir']
import re, sys, subprocess, pandas as pd
C = "India|Australia|New Zealand|Sri Lanka|South Africa|West Indies|England|Afghanistan|Zimbabwe|USA|Bangladesh|Ireland"
T = "CSK|DC|GT|KKR|LSG|MI|PBKS|RCB|RR|SRH"
ROLE = {"BATTER": "BAT", "ALL-ROUNDER": "AR", "WICKETKEEPER": "WK", "BOWLER": "BOWL"}
TIER = [(200, 82), (150, 72), (125, 66), (100, 60), (75, 54), (50, 46), (40, 42), (0, 38)]

def parse(pdf):
    txt = subprocess.run(["pdftotext", "-layout", pdf, "-"], capture_output=True, text=True).stdout
    rows = []
    for l in txt.splitlines():
        l = " ".join(l.split())
        m = re.match(rf"^(\d+) (\d+) ([A-Z]+\d) (.+?) ({C}) (.*?)(\d\d/\d\d/\d{{4}}) (\d+) (BATTER|ALL-ROUNDER|WICKETKEEPER|BOWLER) (.*?)(Capped|Uncapped|Associate) (\d+) ", l)
        if not m: continue
        sr, setno, sc, name, ctry, _, _, age, role, mid, cu, res = m.groups()
        team = re.search(rf"\b({T})\b", mid)
        rows.append(dict(sr=int(sr), set_no=int(setno), set=sc, name=name, country=ctry, role=ROLE[role], base_cr=int(res) / 100,
                         age=int(age), status=cu, ipl2026_team=team[1] if team else "",
                         style=re.sub(rf"\s*\d+|\b({T})\b", "", mid).strip()))
    return pd.DataFrame(rows)

def rating(r, s):
    v = next(x for k, x in TIER if r.base_cr * 100 >= k)          # reserve-price tier (BCCI's own valuation)
    if r.status == "Uncapped" and r.ipl2026_team: v += 2           # has IPL exposure
    if r.status == "Uncapped" and r.age <= 22: v += 3              # upside
    if r.age >= 35: v -= 4                                         # decline / short shelf-life
    if s is not None:
        b, m = 0, s.matches
        if pd.notna(m) and m:
            if pd.notna(s.runs): b = max(b, 10 if s.runs / m >= 50 else 7 if s.runs / m >= 40 else 4 if s.runs / m >= 30 else 0)
            if pd.notna(s.wkts): b = max(b, 10 if s.wkts / m >= 2 else 7 if s.wkts / m >= 1.5 else 4 if s.wkts / m >= 1 else 0)
        elif pd.notna(s.wkts) and s.wkts >= 15: b = 6
        if pd.notna(s.econ) and s.econ <= 5: b += 4
        v += min(b, 12)
    return max(30, min(92, v))

def smat_text(s):
    if s is None: return ""
    p = [f"{s.team}"]
    if pd.notna(s.matches): p.append(f"{int(s.matches)} m")
    if pd.notna(s.runs): p.append(f"{int(s.runs)} runs" + (f" (HS {s.hs})" if pd.notna(s.hs) else ""))
    if pd.notna(s.wkts): p.append(f"{int(s.wkts)} wkts" + (f", best {s.best}" if pd.notna(s.best) else ""))
    if pd.notna(s.econ): p.append(f"econ {s.econ}")
    return " · ".join(p) + (" ⚠ probable match" if s.confidence != "verified" else "")

def availability(r, av):
    inj, ash, note, basis = "None", "None", [], ""
    if r.country in ("England", "Australia"):
        ash, basis = "Low", "derived"; note.append("Ashes starts 18 Jun 2027, IPL ends 15 May: only NOC/rest-management risk")
    if r.age >= 38: inj, basis = "Medium", "derived"; note.append(f"Age {r.age}: recovery/workload risk")
    if r.name in av.index:
        a = av.loc[r.name]; inj, ash, basis, note = a.injury_risk, a.ashes_risk, a.basis, [a.note]
    return inj, ash, "; ".join(note), basis

if __name__ == "__main__":
    df = parse(sys.argv[1]); sm = pd.read_csv(AUC + "/smat.csv").set_index("name")
    get = lambda n: next(sm.loc[[n]].itertuples()) if n in sm.index else None
    df["rating"] = [rating(r, get(r.name)) for r in df.itertuples()]
    df["smat"] = [smat_text(get(n)) for n in df["name"]]
    av = pd.read_csv(AUC + "/availability.csv").set_index("name")
    df[["injury_risk", "ashes_risk", "avail_note", "avail_basis"]] = [availability(r, av) for r in df.itertuples()]
    df.to_csv(AUC + "/pool.csv", index=False); print(len(df), "players;", (df.smat != "").sum(), "with SMAT data")
