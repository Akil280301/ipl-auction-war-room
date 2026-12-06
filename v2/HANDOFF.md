# HANDOFF - IPL 2027 Auction War Room (v3)

## Goal
Streamlit + SQLite dashboard for a **mock IPL mini-auction** at the user's university (real auction 16 Dec 2026, Goa). Rules: squad **18-25** (teams may stop anywhere in that range), max **8 overseas**, **Rs 18 Cr** overseas fee cap, Rs 5 L bid ticks, no RTM, 282-player pool (74 overseas). User works on **Windows / VS Code**, folder `C:\Users\akile\Downloads\ipl-auction-dashboard\ipl-auction-dashboard`. Run: `streamlit run app.py`.

## Files
| File | Purpose |
|---|---|
| `app.py` | UI. Pages: Room, Matchmaking, Squad, Teams, Pool, On & off, Franchise intel, How it works, Log |
| `engine.py` | Rules + `TARGET_SIZE` (intended final squad, set from sidebar), `role_target()`, `count_gap()` |
| `advisor.py` | need / similarity / fit / price prediction / release context / backups. `W_FIT` weights |
| `intel.py` | **New in v3**: captaincy, coach links, home-ground lean, bowling variety, rival desperation, stop limit, "do I have a spot" |
| `ui.py` | Theme, CSS, `fx()` = 5-second sold effect (wash + confetti + popup, CSS only) |
| `db.py`, `stats.py`, `photos.py`, `sync.py` | SQLite, Cricsheet matching, Wikimedia photos, live pool sync |
| `scripts/build_stats.py`, `scripts/build_pool.py` | Build `data/player_season_stats.csv` (run locally; Cricsheet is blocked from the cloud) |
| `data/` | `squads_2027.csv` (retained/traded, now with bowling `type`), `released_2027.csv`, `adjustments_2027.csv` (Jansen), `captains_2027.csv`, `franchise_staff_2027.csv`, `franchise_venues_2027.csv`, `leadership_2027.csv`, `coach_links.csv`, `name_overrides.csv`, `availability_2027.csv`, pool CSV |

## What v3 changed
1. **Navigation**: no more dropdown. Prev / Next / Next set, type-to-find (search buttons), clickable "On deck" strip; after SOLD/Unsold it auto-advances in auction order.
2. **Sold effect**: ~5 s only (team-colour wash + CSS confetti + popup), then everything returns to normal. Time-stamped so it survives a rerun mid-effect. Nothing persists.
3. **Mind games panel** (Room page): captaincy (is he captain material, is the franchise's captaincy open, which rivals hunt a captain), coaches & links (speciality match e.g. left-arm pacer vs CSK's Zaheer/Mohit/Morkel, nationality link, home-ground lean, bowling variety), bidding war (rival desperation score, stance LET HIM GO / FIGHT / TOP BIDDER, price-push option, stop limit, winner's curse), "Do I have a spot" (proven players ahead, 4-overseas XI rule, squad vs intended size, purse after winning, Plan B), pre-paddle checklist.
4. **Franchise intel page**: captaincy watch, staff list, which pool players each franchise's staff would favour.
5. **Flexible squad size**: sidebar slider "Squad size I expect to finish at" (18-25, default 22). Role targets scale (22-man base 6 BAT/3 WK/5 AR/8 BOWL); once a team reaches the size need drops to 35 %; below 18 is a must-fill. Reserve logic still guarantees 18.
6. Fit weights: need .30, quality .20, style .12, continuity .10, afford .10, slot .12, intel .06.

## Honest caveats (tell the user)
- **Not machine learning**: rule-based + cosine similarity; no trained model (no historic auction-price data).
- Coach / captain facts come from press reports Oct-Nov 2026 and are tagged `confirmed` / `reported` in the CSVs. Verify: MI head coach (Pollard vs Jayawardene), KKR / LSG / SRH captains undecided, DC captain Axar vs Pant, Dhoni's formal role, Ganguly/Nehra/etc. Edit the CSVs freely.
- Bowling **speed (140 km/h+) is not in any open data**; only style (left/right arm, fast/medium/spin) from the pool CSV. Add known links to `data/coach_links.csv`.
- Home-ground lean is indicative general knowledge.
- Photos use Wikimedia on demand and were **never tested from the cloud**; initials fallback. Google Images not used.
- Only ~100/282 pool players matched to Cricsheet until SMAT rows are loaded (re-run `scripts/build_stats.py`; add fixes to `data/name_overrides.csv`).
- Release reasons are **inferred**; iplt20 publishes none. Marco Jansen retirement applied via `adjustments_2027.csv`.
- Overseas players with Rs 2 Cr base can be predicted at ~Rs 10 Cr: calibrate with the "Price level" slider; market heat adapts as sales are recorded.
- Rival ceilings are model estimates, not knowledge of what friends will actually do.

## Ideas for next chat
- Tune desperation/price after a real mock run; log predicted vs actual hammer to calibrate.
- Add per-team "plan" (target list with max prices) and set-by-set shortlist; export sale log to Excel.
- Train a regression on past auction prices if the user supplies a CSV.
- Add bowling-speed column to the pool CSV if the user gathers it.

## Paste-ready prompt for next chat
"I'm continuing the IPL 2027 Auction War Room (Streamlit + SQLite). I'm attaching the project folder and HANDOFF.md. Read the handoff first. Current state: v3 with fast navigation, 5-second sold effect, mind-games intel panel, 18-25 flexible squad size. Next I want: <your request>."
