"""Orchestrated data pipeline (Prefect).  python pipeline.py [--refresh-stats]

    validate inputs (pandera)  ->  [refresh Cricsheet stats]  ->  dbt build (staging, marts, tests)  ->  export marts to Parquet  ->  summary

Each step is a Prefect task with retries and logging; the flow fails loudly if validation or any dbt test fails.
"""
import argparse, os, subprocess, sys
import duckdb, pandas as pd
from prefect import flow, task, get_run_logger
import config, schemas

ROOT = os.path.dirname(os.path.abspath(__file__)); os.chdir(ROOT)


@task
def ensure_history():
    """The warehouse always has an auction-history table; before the first upload it is just empty."""
    import history
    if not os.path.exists(history.PATH): history.save(pd.DataFrame(columns=history.COLS))


@task
def validate_inputs():
    log = get_run_logger(); C = config.get(); n = 0
    for name, path, schema in (("squads", C["path"]["squads"], schemas.SQUADS), ("pool", C["path"]["pool"], schemas.POOL), ("season stats", "data/player_season_stats.csv", schemas.SEASON_STATS), ("auction history", "data/auction_history.csv", schemas.HISTORY)):
        if name == "auction history":
            import history; df = history.load(path)
        else: df = pd.read_csv(path, keep_default_na=False)
        try: schema.validate(df, lazy=True)
        except Exception as e:                                                   # SchemaErrors carries a table of failures
            bad = getattr(e, "failure_cases", None); log.error(f"{name}: contract violated\n{bad.head(10) if bad is not None else e}"); raise
        log.info(f"{name}: {len(df):,} rows OK"); n += 1
    return n


@task(retries=2, retry_delay_seconds=20)
def refresh_stats():
    subprocess.run([sys.executable, "scripts/build_stats.py", "--comps", "smat", "ipl", "t20i"], check=True)


@task
def dbt_build():
    C = config.get(); env = {**os.environ, "DBT_SEND_ANONYMOUS_USAGE_STATS": "false"}
    r = subprocess.run(["dbt", "build", "--project-dir", "warehouse", "--profiles-dir", "warehouse", "--vars", f"{{auction_dir: {os.path.relpath(C['dir'], ROOT).replace(os.sep, '/')}}}"], env=env, capture_output=True, text=True)
    get_run_logger().info(r.stdout[-1500:])
    if r.returncode: raise RuntimeError("dbt build failed (a model or a data test)\n" + r.stdout[-3000:])


@task
def export_parquet():
    os.makedirs("data/marts", exist_ok=True); con = duckdb.connect("data/warehouse.duckdb", read_only=True); out = []
    for (t,) in con.execute("select table_name from information_schema.tables where table_name like 'mart_%'").fetchall():
        con.execute(f"copy {t} to 'data/marts/{t}.parquet' (format parquet)"); out.append((t, con.execute(f"select count(*) from {t}").fetchone()[0]))
    return out


@flow(name="auction-data-pipeline", log_prints=True)
def run(refresh=False):
    ensure_history(); validate_inputs()
    if refresh: refresh_stats()
    dbt_build(); marts = export_parquet()
    for t, n in marts: print(f"{t}: {n:,} rows -> data/marts/{t}.parquet")


if __name__ == "__main__":
    ap = argparse.ArgumentParser(); ap.add_argument("--refresh-stats", action="store_true"); run(ap.parse_args().refresh_stats)
