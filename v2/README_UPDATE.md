# Quick notes
- Run: `streamlit run app.py` (from the folder with app.py).
- Stats: `python scripts/build_stats.py --comps smat ipl t20i` -> data/player_season_stats.csv (shared by all auctions).
- New auction: `python scripts/new_auction.py <slug> "<Title>" --activate`, fill the CSVs in auctions/<slug>/, edit auction.json.
- Coach evidence: data/coach_history.csv (add rows with a source link). Captains/staff: auctions/<slug>/captains.csv, staff.csv.
- See HANDOFF.md for the full picture.
