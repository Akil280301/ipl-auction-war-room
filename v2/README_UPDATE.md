# What changed in v2 (read me first)
1. Delete `auction.db` once (or just run: it auto-migrates and re-seeds purses + squads; mock sales reset).
2. Copy every file in this zip over your project (keep your own `data/player_season_stats.csv`, or re-run build_stats - see below).
3. `pip install -r requirements.txt` then `streamlit run app.py`.
4. Re-run stats (adds SMAT, leagues and a team column that improves name matching):
   `python scripts/build_stats.py --comps smat ipl t20i bbl psl sa20 ilt20 mlc cpl hundred blast --from-year 2024`
New data files: squads_2027.csv, released_2027.csv, adjustments_2027.csv (Marco Jansen), name_overrides.csv, player_images.csv (auto).
