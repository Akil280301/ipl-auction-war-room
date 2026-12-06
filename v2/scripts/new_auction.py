"""Create a blank auction pack for a future auction (mega auction, another league, a college mock...).

    python scripts/new_auction.py ipl_2028_mega "IPL 2028 Mega Auction" --date "Nov 2027" --venue "TBD" --teams CSK MI RCB ...

It creates auctions/<slug>/ with auction.json + empty CSV templates, and (with --activate) points auctions/active.txt at it.
Then fill in: pool.csv (players), squads.csv (retained players), released.csv, and the purses/rules in auction.json.
Mega-auction tips: set min_squad/max_squad/max_overseas/value_ceiling/role_targets in auction.json 'rules'; put each team's retained
players in squads.csv (status = retained) and the purse left after retentions in auction.json 'teams'.
"""
import argparse, json, os, shutil, sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
HEADERS = {
    "pool.csv": "sr,set_no,set,name,country,role,base_cr,age,status,ipl2026_team,style,rating,smat,injury_risk,ashes_risk,avail_note,avail_basis",
    "squads.csv": "team,name,role,overseas,status,type",
    "released.csv": "team,name,note", "adjustments.csv": "team,purse_lakh,squad,overseas,note",
    "captains.csv": "team,captain,status,candidates,note", "staff.csv": "team,name,role,nationality,speciality,confidence",
    "venues.csv": "team,ground,lean,note", "leadership.csv": "name,tag", "coach_links.csv": "coach,player,note",
    "availability.csv": "name,injury_risk,ashes_risk,basis,note", "smat.csv": "name,team,matches,runs,hs,wkts,econ,best,confidence,note",
}


def main():
    ap = argparse.ArgumentParser(); ap.add_argument("slug"); ap.add_argument("title")
    ap.add_argument("--date", default="TBD"); ap.add_argument("--venue", default="TBD"); ap.add_argument("--league", default="IPL")
    ap.add_argument("--teams", nargs="+", default=["CSK", "DC", "GT", "KKR", "LSG", "MI", "PBKS", "RCB", "RR", "SRH"])
    ap.add_argument("--purse-cr", type=float, default=120.0, help="starting purse per team in crore (mega auctions: ~120)")
    ap.add_argument("--from", dest="src", default=None, help="copy rules and file layout from an existing auction slug")
    ap.add_argument("--activate", action="store_true"); a = ap.parse_args()
    d = os.path.join(ROOT, "auctions", a.slug)
    if os.path.exists(d): sys.exit(f"{d} already exists")
    src = a.src or next(x for x in sorted(os.listdir(os.path.join(ROOT, "auctions"))) if os.path.exists(os.path.join(ROOT, "auctions", x, "auction.json")))
    base = json.load(open(os.path.join(ROOT, "auctions", src, "auction.json")))
    os.makedirs(d)
    base.update(name=a.title, league=a.league, date=a.date, venue=a.venue, notes=[],
                teams=[dict(code=t, name=t, purse=int(a.purse_cr * 100), squad=0, overseas=0) for t in a.teams])
    json.dump(base, open(os.path.join(d, "auction.json"), "w"), indent=2)
    for f, h in HEADERS.items(): open(os.path.join(d, f), "w", encoding="utf-8").write(h + "\n")
    if a.activate: open(os.path.join(ROOT, "auctions", "active.txt"), "w").write(a.slug + "\n")
    print("created", d, "\nnext: fill pool.csv / squads.csv, edit auction.json (purses, rules), then set auctions/active.txt to", a.slug)


if __name__ == "__main__":
    main()
