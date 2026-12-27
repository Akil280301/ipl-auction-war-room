# Auction War Room - interview guide (Data Analyst + Data Engineer)

Use this to explain the project in plain business language. Everything below is something that exists in the repo; the "Do not claim" list at the end is what does not.

## 1. The 30-second pitch
"I built a decision-support tool for a salary-cap-style player auction: ten franchises, fixed budgets, squad-size and foreign-player limits, and every sale changes everyone's constraints. I ingest public ball-by-ball match data, clean and join it to the auction roster, model each player's value and each team's need, and the app recommends a maximum bid and a stop limit live. I also built the data pipeline, tests and CI behind it."

Domain translation for US interviewers: *cricket franchise league = sports league with a salary cap; auction = the draft/free-agency market; overseas limit = roster-composition rule; purse = cap space.*

## 2. Architecture (one picture)
```
Cricsheet ball-by-ball JSON ──► scripts/build_stats.py ──► data/*.csv (player-season, venue, phase splits)
                                                                │
auction packs (pool.csv, squads.csv, auction.json) ─────────────┤
                                                                ▼
                  pandera data contracts (schemas.py)  ──► fail fast on bad rows
                                                                ▼
        Prefect flow (pipeline.py) ──► dbt-duckdb: staging views ► marts ► 14 data tests ──► Parquet
                                                                │
   Streamlit app (app.py) ◄── pandas/numpy models ◄── stats.py, talent.py, advisor.py, ml.py
        │                         
        └── SQLite (db.py): live auction state (purses, squads, sales log)   [OLTP]
```
Two stores on purpose: **SQLite** for small transactional state (every sale is an atomic write); **DuckDB** for analytical queries over millions of ball-level aggregates [OLAP]. Say the OLTP vs OLAP distinction out loud - interviewers like it.

## 3. What each piece does (and why that tool)
| Piece | What | Why this choice |
|---|---|---|
| `scripts/build_stats.py` | Downloads Cricsheet zips, parses ball-by-ball JSON, aggregates per player / season / competition / venue / phase. Caches downloads, re-runnable (idempotent). | Public, free, row-level source; JSON needs real parsing. |
| Entity resolution (`stats.match`) | Joins auction names to stats names: exact → initials+surname → surname + team/country hints → fuzzy (difflib); manual override table; match-review CSV written for audit. | No shared ID between sources; this is a classic record-linkage problem. Report match rate honestly (≈64% of pool). |
| `schemas.py` (pandera) | Data contracts: types, allowed values, uniqueness, "runs ≤ 6 per ball". | Catch bad data before it reaches models. |
| `warehouse/` (dbt + DuckDB) | Staging views, 3 marts (career, season trend with `LAG` window, pool coverage), 12 tests (unique, not_null, accepted_values, 2 singular tests). | SQL transformations versioned and tested - the standard analytics-engineering workflow. |
| `pipeline.py` (Prefect) | Orchestrates validate → (refresh) → dbt build → Parquet export, with retries and logging. | Shows orchestration thinking; a scheduler (cron/GitHub Actions) triggers it. |
| `db.py` (SQLite) | Live state; undo/reset also reset the AUTOINCREMENT counter so numbering stays correct. | Zero-ops transactional store for a single-server app. |
| `config.py` + auction packs | Every auction is a folder with its own rules; a new auction needs no code. | Config-driven design; same app runs another league. |
| Tests + CI | 14 pytest tests (rules engine, DB numbering, contracts, simulation, shrinkage); GitHub Actions runs lint, tests and the pipeline on each push and weekly. | Reproducibility. |
| Docker | Two targets: app, pipeline. | Same environment everywhere. |

## 3b. Auction history (all past auctions)
- **Ingest:** `history.py` accepts any season's CSV: it auto-detects columns (season, player, team, price, base, role, country, sold/unsold), parses money in crore/lakh/rupee or text forms ("₹ 12.5 Cr"), maps old franchise names to codes (Daredevils → DC, Kings XI → PBKS), and shows a preview.
- **Upsert by season:** uploading next year's file (or the full file again) replaces only the seasons it contains, so loads are idempotent - a data-engineering talking point.
- **Use in the app:** the Room shows the player's own past auctions, a price anchor from comparable past buys (same base-price band, type, overseas flag; recent seasons weighted more; works on price÷base multiples so no inflation adjustment is needed), and how each team in the room has bought that type of player.
- **Honesty built in:** a backtest predicts the latest season using only earlier seasons and the page says when the method is NOT better than a naive rule.
- **Warehouse:** `stg_history` + `mart_team_spend` (spend, buys, median price over base, overseas share per team per season), schema-checked with pandera.
- **Limit to state:** history has prices, not performance, so it is a market anchor, not a player-quality model.

## 4. The analytics/modelling, in plain language
1. **True-talent estimate (empirical-Bayes shrinkage, `talent.py`).** A 40-ball strike rate of 190 is mostly luck. I estimate how much real skill varies between players, then blend each player's number toward the average in proportion to how little data he has (weight = τ² / (τ² + σ²/n)). Result: an estimated true strike rate ± uncertainty, and a rating adjustment capped at ±6. *Interview line: "partial pooling - the same idea as James-Stein or multilevel models."*
2. **Need and fit score.** Team need = shortfall in role vs target (from the actual squad); fit = weighted sum of need, quality, style complement (cosine similarity of style vectors), continuity, affordability, slots, and staff/venue links. It is an index, not a probability.
3. **Playing-XI optimiser (integer linear programming, `scipy.milp`).** Picks the best XI under rules (keeper, ≥3 batters, ≥5 bowling options, ≤4 overseas), re-solves with the candidate. Output: would he play, who is pushed out, XI strength change → "what is my purpose for bidding?"
4. **Auction simulation (Monte Carlo, `ml.simulate_auction`).** Each rival's private valuation ~ lognormal around its model ceiling (σ=18%, an assumption). In an ascending auction the price is the second-highest valuation. 5,000 runs give the price distribution, likely buyers, and *my win probability at each stop limit*.
5. **Budget plan.** Floor for every empty slot, then the rest split by slots × unit price × need.
6. **Price model (optional, `scripts/train_price_model.py`).** Gradient boosting on real recorded sales, 5-fold cross-validated against the rule-based value. Off until real results are loaded; never claim accuracy for it.

## 5. Data Analyst answers
**What business question?** Should this team bid for this player, how high, and what is the alternative? Output is a bid ceiling, a stop limit and a verdict.
**KPIs I defined:** strike rate by phase, economy by phase, dot-ball %, six rate, estimated true talent (±), role need %, XI strength delta, win probability at a stop limit, price level vs model value ("market heat").
**How did you validate?** Data: contracts + dbt tests + match-rate audit. Logic: unit tests on rules. Models: *not* validated against real prices yet - I built the export/CV path to do that once real results are loaded. (Saying this is a strength.)
**A finding / insight story:** pick one you actually saw, e.g. "the raw strike rate overstated thin-sample players; shrinkage moved ratings by up to ±6 and changed who made the XI."
**Metric you chose not to use and why:** raw averages for <100 balls - high variance.
**Stakeholder view:** the Room page shows verdict first, evidence second; sidebar adjusts the price level live as the room runs hot/cold.
**What would you do next?** Calibrate σ and price level on the real 2027 results; A/B the model ceilings vs actual prices.

## 6. Data Engineer answers
**Walk me through the pipeline.** Extract (Cricsheet zips, cached) → transform (parse JSON, aggregate, entity-resolve) → validate (pandera) → load/model (dbt on DuckDB: staging → marts) → test (dbt tests) → publish (Parquet) → serve (Streamlit reads CSV/Parquet + SQLite).
**Idempotency?** Download cache + deterministic aggregation + `create or replace` models; re-running gives the same output.
**Data quality?** Three layers: contracts before load, dbt tests after transform, a match-review CSV for the join. The LSG squad error (one extra player) was found by a count check against the official table - good concrete example.
**Schema/modelling choices:** staging views (1:1 with sources) → marts (tables) - the layered pattern; keys are normalised names/IDs.
**Why DuckDB not Postgres/Snowflake?** Embedded columnar OLAP, reads CSV/Parquet directly, zero infrastructure for this data size (millions of rows). I'd move to a warehouse if multiple writers or TB-scale.
**Why SQLite for state?** Single-writer, transactional, no server. Known limit: one shared DB per server and no auth - for multi-user I'd use Postgres.
**Orchestration:** Prefect flow with retries; in production a scheduler (GitHub Actions cron here) triggers it.
**Scaling/failure modes:** source schema change → contract fails loudly; name collisions → override table; partial download → retries/cache.
**CI/CD:** push → lint, tests, full pipeline; Streamlit Cloud redeploys from `main`.
**Bug story (good for behavioural questions):** after undo/reset the log's next ID continued from the old counter - SQLite AUTOINCREMENT keeps `sqlite_sequence`. I reset it explicitly and wrote a regression test.

## 7. Behavioural stories (STAR)
- **Ambiguous requirements:** user wanted "a better tool"; I translated into rules, data sources, acceptance tests, shipped in versions v2→v6.
- **Data conflict:** official purse table vs my squad file disagreed; I reconciled player-by-player from screenshots and added a count check so it can't silently recur.
- **Tradeoff:** chose heuristics + shrinkage over a black-box model because no labelled price history existed; documented assumptions (σ, 3.0 runs variance).

## 8. Resume bullets (one line each)
**Data Analyst:** Built a Streamlit decision tool for a capped-budget player auction using Bayesian-shrunk player ratings, a lineup optimiser and a Monte Carlo bidding simulation.
**Data Analyst:** Defined phase/venue KPIs from ball-by-ball data to support bid-or-pass recommendations for 10 franchises.
**Data Engineer:** Built an orchestrated pipeline (Prefect, dbt-duckdb, pandera, Parquet) with 14 data tests and CI (GitHub Actions, Docker).
**Data Engineer:** Resolved player identities across sources (fuzzy matching + overrides) and kept live state in SQLite with transactional undo/reset.

## 9. Do not claim
Airflow, Spark, Kafka/streaming, a cloud warehouse (Snowflake/BigQuery), Kubernetes, a validated price-prediction model, "deep learning", or production users. Say "Prefect locally and GitHub Actions for scheduling". If asked about accuracy: "the price model is cross-validated on real results once recorded; today the live system is rule-based plus statistical estimates."

## 10. Numbers to check on your own machine before an interview
Player-season rows (`player_season_stats.csv`), stats-matched share (sidebar), dbt `PASS=` count from `python pipeline.py`, pytest count. Quote your own run, not this file.
