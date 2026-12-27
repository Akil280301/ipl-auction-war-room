"""Build a small analytical warehouse from the pipeline outputs, with SQL marts and data-quality checks.

    python scripts/build_warehouse.py

raw CSVs (data/, auctions/<active>/)  ->  DuckDB tables (staging)  ->  SQL marts  ->  data/marts/*.parquet  +  data/dq_report.csv
The app reads dq_report.csv on the 'Models & data' page. Needs: pip install duckdb pyarrow
"""
import os, sys, datetime
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__))); sys.path.insert(0, ROOT)
import duckdb, pandas as pd, config

DATA = os.path.join(ROOT, "data"); MARTS = os.path.join(DATA, "marts")


def q(path): return path.replace("\\", "/")


def main():
    os.makedirs(MARTS, exist_ok=True); C = config.get(); A = C["dir"]
    con = duckdb.connect(os.path.join(DATA, "warehouse.duckdb"))
    # ---- staging: one table per source, loaded with explicit types where it matters
    con.execute(f"CREATE OR REPLACE TABLE stg_season AS SELECT * FROM read_csv_auto('{q(os.path.join(DATA, 'player_season_stats.csv'))}', header=true)")
    con.execute(f"CREATE OR REPLACE TABLE stg_pool AS SELECT * FROM read_csv_auto('{q(os.path.join(A, 'pool.csv'))}', header=true)")
    con.execute(f"CREATE OR REPLACE TABLE stg_squads AS SELECT * FROM read_csv_auto('{q(os.path.join(A, 'squads.csv'))}', header=true)")
    for name, f in (("stg_venue_player", "player_venue_stats.csv"), ("stg_venue", "venue_profile.csv")):
        p = os.path.join(DATA, f)
        if os.path.exists(p): con.execute(f"CREATE OR REPLACE TABLE {name} AS SELECT * FROM read_csv_auto('{q(p)}', header=true)")
    have_v = os.path.exists(os.path.join(DATA, "player_venue_stats.csv"))
    # ---- marts (SQL): career line per player, form trend, venue-tier split
    con.execute("""CREATE OR REPLACE TABLE mart_player_career AS
        SELECT player_id, ANY_VALUE(player) AS player, COUNT(DISTINCT comp || season) AS player_seasons, SUM(matches) AS matches, SUM(bat_runs) AS runs, SUM(bat_balls) AS balls,
               ROUND(100.0 * SUM(bat_runs) / NULLIF(SUM(bat_balls), 0), 1) AS strike_rate, SUM(wkts) AS wickets,
               ROUND(6.0 * SUM(bowl_runs) / NULLIF(SUM(overs_bowled) * 6, 0), 2) AS economy
        FROM stg_season GROUP BY player_id""")
    con.execute("""CREATE OR REPLACE TABLE mart_season_trend AS
        SELECT player_id, season, SUM(matches) AS matches, ROUND(100.0 * SUM(bat_runs) / NULLIF(SUM(bat_balls), 0), 1) AS strike_rate,
               ROUND(SUM(bat_runs) * 1.0 / NULLIF(SUM(outs), 0), 1) AS bat_avg,
               ROUND(SUM(bat_runs) * 1.0 / NULLIF(SUM(outs), 0), 1) - LAG(ROUND(SUM(bat_runs) * 1.0 / NULLIF(SUM(outs), 0), 1)) OVER (PARTITION BY player_id ORDER BY season) AS avg_change
        FROM stg_season GROUP BY player_id, season""")
    if have_v:
        con.execute("""CREATE OR REPLACE TABLE mart_venue_split AS
            SELECT v.player_id, p.pitch, SUM(v.matches) AS matches, ROUND(100.0 * SUM(v.bat_runs) / NULLIF(SUM(v.bat_balls), 0), 1) AS strike_rate,
                   ROUND(6.0 * SUM(v.bowl_runs) / NULLIF(SUM(v.bowl_balls), 0), 2) AS economy
            FROM stg_venue_player v JOIN stg_venue p USING (venue) GROUP BY v.player_id, p.pitch""")
    con.execute("""CREATE OR REPLACE TABLE mart_pool_coverage AS
        SELECT p.role, COUNT(*) AS players, COUNT(*) FILTER (WHERE p.status = 'Capped') AS capped FROM stg_pool p GROUP BY p.role""")
    # ---- data-quality checks: each returns the number of offending rows (0 = pass)
    checks = [
        ("season stats: duplicate (player, comp, season)", "SELECT COUNT(*) FROM (SELECT player_id, comp, season FROM stg_season GROUP BY ALL HAVING COUNT(*) > 1)"),
        ("season stats: negative counts", "SELECT COUNT(*) FROM stg_season WHERE bat_runs < 0 OR bat_balls < 0 OR wkts < 0"),
        ("season stats: more runs than possible (>6/ball avg)", "SELECT COUNT(*) FROM stg_season WHERE bat_balls > 0 AND bat_runs > 6 * bat_balls"),
        ("pool: duplicate player names", "SELECT COUNT(*) FROM (SELECT name FROM stg_pool GROUP BY name HAVING COUNT(*) > 1)"),
        ("pool: missing country or role", "SELECT COUNT(*) FROM stg_pool WHERE country IS NULL OR role IS NULL"),
        ("pool: base price not positive", "SELECT COUNT(*) FROM stg_pool WHERE base_cr IS NULL OR base_cr <= 0"),
        ("squads: unknown team code", f"SELECT COUNT(*) FROM stg_squads WHERE team NOT IN ({','.join(repr(t['code']) for t in C['teams'])})"),
        ("squads: duplicate player in one team", "SELECT COUNT(*) FROM (SELECT team, name FROM stg_squads GROUP BY ALL HAVING COUNT(*) > 1)"),
        ("squads: player also in unsold pool", "SELECT COUNT(*) FROM stg_squads s JOIN stg_pool p ON lower(s.name) = lower(p.name) WHERE s.status <> 'retired'"),
    ]
    rows = []
    for name, sql in checks:
        n = con.execute(sql).fetchone()[0]; rows.append(dict(check=name, bad_rows=n, status="PASS" if n == 0 else "FAIL", run_at=datetime.datetime.now().isoformat(timespec="seconds")))
    for t in C["teams"]:                            # official counts vs squad file
        n = con.execute(f"SELECT COUNT(*) FROM stg_squads WHERE team = '{t['code']}' AND status <> 'retired'").fetchone()[0]
        rows.append(dict(check=f"{t['code']}: squad file count equals official {t['squad']}", bad_rows=abs(n - t["squad"]), status="PASS" if n == t["squad"] else "FAIL", run_at=datetime.datetime.now().isoformat(timespec="seconds")))
    rep = pd.DataFrame(rows); rep.to_csv(os.path.join(DATA, "dq_report.csv"), index=False)
    for t in [r[0] for r in con.execute("SHOW TABLES").fetchall() if r[0].startswith("mart_")]:
        con.execute(f"COPY {t} TO '{q(os.path.join(MARTS, t + '.parquet'))}' (FORMAT PARQUET)")
    print(rep.to_string(index=False)); print(f"\n{(rep.status == 'PASS').sum()}/{len(rep)} checks passed; marts in {MARTS}")
    return 0 if (rep.status == "PASS").all() else 1


if __name__ == "__main__":
    sys.exit(main())
