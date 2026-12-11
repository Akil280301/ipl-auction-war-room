# HANDOFF - Auction War Room (v4: multi-auction, evidence-based coach intel, role budgets)

## What this is
Streamlit + SQLite dashboard that advises a team during a (mock) cricket auction: role need from the real squad, fit score, price prediction, rival desperation, stop limits, captaincy and coach intel, release/re-buy logic, backups, sale logging with a 5-second sold effect. First use: the user's **university mock of the IPL 2027 mini-auction** (real auction 16 Dec 2026, Goa). User works on **Windows / VS Code**, hosts on **Streamlit Community Cloud** from GitHub `Akil280301/ipl-auction-war-room`, repo root contains a `v2/` folder (main file path **`v2/app.py`**). Everyone who opens the link shares ONE auction (one SQLite file on the server; wiped when the app restarts).

## Layout
```
v2/
  app.py            UI (chdir to its own folder so it works from a subfolder)
  config.py         loads the ACTIVE auction pack (env AUCTION, else auctions/active.txt); config.boot() pushes rules into engine
  engine.py         rules (all from config): squad min/max, overseas max + optional fee cap, tick, role targets, TARGET_SIZE slider, fair_value
  db.py             SQLite per auction (auctions/<slug>/auction.db), seeded from auction.json teams + squads.csv + adjustments.csv
  advisor.py        need / fit / predict / bid_plan / budget_plan / release context / backups
  intel.py          captaincy, coach evidence (data/coach_history.csv), venue lean, bowling variety, rival desperation, stop_limit, spot_check
  ui.py             theme (unknown teams get generated colours), CSS, fx() 5-second sold effect
  stats.py, photos.py, sync.py, scripts/build_stats.py, scripts/build_pool.py, scripts/new_auction.py
  auctions/
    active.txt                 name of the active pack
    ipl_2027_mini/             auction.json (rules, teams+purses, notes, file names) + pool.csv squads.csv released.csv adjustments.csv
                               captains.csv staff.csv venues.csv leadership.csv coach_links.csv availability.csv smat.csv
  data/             SHARED across auctions: player_season_stats.csv (Cricsheet, user builds locally), name_overrides.csv,
                    player_images.csv (photo cache), coach_history.csv (sourced coach track records)
```

## Future auctions (user request 3)
`python scripts/new_auction.py ipl_2028_mega "IPL 2028 Mega Auction" --date "Nov 2027" --venue TBD --purse-cr 120 --activate`
then fill `pool.csv` (same columns as the 2027 pool), `squads.csv` (retained players: team,name,role,overseas,status,type), `released.csv`, edit `auction.json` (team purses after retentions, `rules`: min/max squad, max_overseas, overseas_fee_cap or null, value_ceiling = what a rating-100 player is worth in lakh, role_targets, base_size). Active pack is chosen by `auctions/active.txt` (or env `AUCTION`), NOT per user, because the server has one shared database. Tested with a throw-away 3-team pack (no overseas cap, squad 3-5): all pages + a sale worked.
**Not built yet for mega auctions:** retention-cost bookkeeping, RTM (right-to-match) logic, auction-order generation, player-pool scraping for other leagues.

## v4 changes (this chat)
1. **Coach intel is evidence-based** (`data/coach_history.csv`): no more "speaks the same language". Each coach row has org, period, player, archetype tags, what they did, source URL and confidence. The Room shows `🎯 coached him before` (exact player), `📈 has improved similar players` (archetype tags overlap: pace/spin/uncapped/young batter/comeback/form dip/all-rounder...), and `•` playing background only for rare types (left-arm pace/spin, keeper) when no record exists. Only the current staff of the franchise count. Franchise intel page lists all rows with source links.
   - Sourced so far (web, Dec 2026): Nehra-Siraj (GT), Nehra GT pace attack (headline), Zaheer at LSG (bowling, role only) and MI (role only), Malinga-Thushara (MI drill), Malinga-Prasidh (RR, headline), Malinga-Pathirana (headline), Ponting-Priyansh Arya / Nehal Wadhera / uncapped batters (PBKS), Sangakkara/RR academy-Jaiswal & Jurel (methods run by Zubin Bharucha), Nayar-Rinku Singh & Varun Chakaravarthy (KKR), Vettori-Harsh Dubey (SRH). **Missing: Pollard, Ganguly, Flower, Langer, Mohit Sharma/Morkel (new CSK staff), Gambhir-era KKR etc.** Zaheer's coaching-methods are NOT documented in the sources found; do not invent. Rows marked "headline only" were seen only as article headlines.
2. **Budget plan** (`advisor.budget_plan`) replaces purse / slots: floor = min base x slots you still plan to add; free money split by role = slots x price of a good player in that role x (1 + need) x 1.6 if ticked as Priority role x 1.15 for batting roles when your captaincy is OPEN. Shown on the Squad page, in the KPI strip ("Top role budget"), in the Advice card (role budget per player + warning if target > 1.5x it) and in `bid_plan` (role_budget). Rivals: `team_fit` lets a team stake 50% of purse on one player, 65% if role need >= 70%, 75% for an open-captaincy team facing a captain-material batter/WK/AR ("all-in" behaviour). Sidebar multiselect "Priority roles for my team".
3. **Generalised to any auction** (see above). Removed hard-coded IPL 2027 text, 18/25/8/Rs 18 Cr; page title, subtitle and notes come from auction.json.
4. Earlier (v3, still true): fast navigation (Prev/Next/Next set/search/on-deck), 5-second sold wash + confetti + popup (CSS, time-stamped), mind-games panel, squad-size slider 18-25 (role targets scale; need drops to 35% once at intended size), fit weights need .30 quality .20 style .12 continuity .10 afford .10 slot .12 intel .06.

## Known caveats (tell the user)
- Rule-based + cosine similarity, **not trained ML** (no historic price data). Rival ceilings are estimates; 2 Cr-base overseas players can be predicted ~Rs 10 Cr: calibrate with the Price level slider; market heat adapts as sales are logged.
- Coach staff/captain CSVs come from press reports (tagged confirmed/reported); verify MI HC (Pollard vs Jayawardene), KKR/LSG/SRH captaincies, DC captain, Dhoni's role, Gareth Batty's role (listed "Assistant coach, reported").
- Bowling speed (140+ km/h) is not in any open data; only style (left/right arm, fast/medium/spin).
- Home-ground lean is indicative. Photos (Wikimedia) untested from the cloud; initials fallback. Release reasons are inferred.
- Only ~100/282 pool players matched to Cricsheet when the stats file lacks SMAT; user generated `player_season_stats.csv` locally with `scripts/build_stats.py --comps smat ipl t20i`.
- Hosting: shared DB resets on restart; anyone with the link can press Reset/Undo (no auth). Offered but not built: password gate, export-to-Excel of the sales log.
- AppTest + Playwright checks were run on the IPL pack and the demo pack; the Streamlit Cloud deploy itself was done by the user.

## Update steps for the user's repo (structure changed in v4)
Unzip over the project; then in the folder that contains `app.py`: `git add -A`, `git commit -m "v4"`, `git push` (-A records the moved/deleted data files). Streamlit redeploys; reboot the app once so a fresh `auctions/ipl_2027_mini/auction.db` is created. Keep their own `data/player_season_stats.csv`.

## Next ideas
Add coach rows for the missing staff; password gate; export sales log; log predicted vs actual hammer to calibrate; RTM/retention for mega auctions; bowling-speed column; train a price regression if past auction prices are provided.

## Paste-ready prompt for next chat
"I'm continuing the Auction War Room (Streamlit + SQLite). Attached: the project folder and HANDOFF.md - read it first. Current state: v4 with auction packs (auctions/<slug>), evidence-based coach intel, role budget plan, fast navigation, 5-second sold effect, squad size 18-25. Next I want: <your request>."

## v5 changes
- Card lists: bullets removed, separated rows. Sidebar price level now follows live sales (tick-box; slider = total level when manual). Reset/undo restart sale numbering (#1). Log shows a clean # column.
- Room: new per-player panel "Coaches, skills & pitches" (coach links incl. same-team overlap from data/coach_stints.csv, skills vs all players, high- vs low-scoring ground record, record at each contender's home ground). Tighter coach pattern matching.
- "On & off" tab renamed "Fitness & availability"; backups exclude any flagged/on-and-off player unless none healthy exist.
- How it works rewritten in plain language.
- **Run once:** `python scripts/build_stats.py --comps smat ipl t20i` (reuses cached zips) to create data/player_venue_stats.csv, data/venue_profile.csv and the phase columns; commit those files. Without them the panel shows a "re-run" hint.
- coach_stints.csv is general knowledge, labelled "verify".
