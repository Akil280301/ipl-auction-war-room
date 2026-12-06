import sqlite3, datetime, pandas as pd
import engine
DB = "auction.db"
POOL = "data/auction_pool_2027.csv"
SQUADS = "data/squads_2027.csv"      # retained + traded-in squads (iplt20.com / press reports)
ADJ = "data/adjustments_2027.csv"    # late changes not yet on the iplt20 purse table (e.g. Marco Jansen retirement)
SCHEMA = "3"
# Official TATA IPL 2027 baseline (iplt20.com press release, 25 Nov 2026). purse in lakh.
SEED = [("CSK","Chennai Super Kings",2805,19,6),("DC","Delhi Capitals",3950,16,4),("GT","Gujarat Titans",875,22,6),
        ("KKR","Kolkata Knight Riders",4165,17,5),("LSG","Lucknow Super Giants",4745,18,5),("MI","Mumbai Indians",3025,16,6),
        ("PBKS","Punjab Kings",1860,19,6),("RCB","Royal Challengers Bengaluru",1415,20,7),("RR","Rajasthan Royals",2705,19,5),
        ("SRH","Sunrisers Hyderabad",4015,18,5)]

import os

def conn():
    c = sqlite3.connect(DB); c.row_factory = sqlite3.Row; return c

def version():
    """Changes whenever the DB is written - used as a cache key so the app only recomputes after a sale/edit."""
    try: return os.stat(DB).st_mtime_ns
    except OSError: return 0

def init():
    with conn() as c:
        c.executescript("""
        CREATE TABLE IF NOT EXISTS teams(code TEXT PRIMARY KEY,name TEXT,purse INT,squad INT,overseas INT,
            bat INT DEFAULT 0,wk INT DEFAULT 0,ar INT DEFAULT 0,bowl INT DEFAULT 0);
        CREATE TABLE IF NOT EXISTS players(id INTEGER PRIMARY KEY AUTOINCREMENT,name TEXT UNIQUE,country TEXT,role TEXT,
            overseas INT,base INT,set_name TEXT,rating INT,status TEXT DEFAULT 'pending');
        CREATE TABLE IF NOT EXISTS sales(id INTEGER PRIMARY KEY AUTOINCREMENT,player_id INT,team TEXT,price INT,ts TEXT);""")
        for col, typ in [("age", "INT"), ("cu", "TEXT"), ("ipl_team", "TEXT"), ("smat", "TEXT"), ("style", "TEXT"), ("inj", "TEXT"), ("ashes", "TEXT"), ("avail_note", "TEXT"), ("avail_basis", "TEXT")]:
            try: c.execute(f"ALTER TABLE players ADD COLUMN {col} {typ}")
            except sqlite3.OperationalError: pass
        c.execute("CREATE TABLE IF NOT EXISTS squad(id INTEGER PRIMARY KEY AUTOINCREMENT,team TEXT,name TEXT,role TEXT,overseas INT,fragile INT,note TEXT,source TEXT)")
        c.execute("CREATE TABLE IF NOT EXISTS meta(k TEXT PRIMARY KEY,v TEXT)")
        try: c.execute("ALTER TABLE sales ADD COLUMN reason TEXT")
        except sqlite3.OperationalError: pass
        row = c.execute("SELECT v FROM meta WHERE k='schema'").fetchone()
        if not row or row[0] != SCHEMA:             # first run of this version: seed purses + retained squads once
            c.execute("DELETE FROM sales"); c.execute("DELETE FROM squad WHERE source IN ('sale','retained')")
            c.execute("UPDATE players SET status='pending'")
            _seed(c, _adjusted(SEED)); _load_squads(c)
            c.execute("INSERT OR REPLACE INTO meta VALUES('schema',?)", (SCHEMA,))
    if not get_players() and os.path.exists(POOL): load_players(pd.read_csv(POOL))

def _adjusted(rows):
    """Apply data/adjustments_2027.csv (purse_lakh, squad, overseas deltas) on top of the official 25-Nov baseline."""
    rows = [list(r) for r in rows]
    if os.path.exists(ADJ):
        for a in pd.read_csv(ADJ).itertuples():
            for r in rows:
                if r[0] == a.team: r[2] += int(a.purse_lakh); r[3] += int(a.squad); r[4] += int(a.overseas)
    return [tuple(r) for r in rows]

def _load_squads(c):
    if not os.path.exists(SQUADS): return
    for r in pd.read_csv(SQUADS).itertuples():
        if r.status == "retired": continue
        c.execute("INSERT INTO squad(team,name,role,overseas,fragile,note,source) VALUES(?,?,?,?,0,?,'retained')",
                  (r.team, r.name, r.role, int(r.overseas), "traded in" if r.status == "traded_in" else ""))

def _seed(c, rows):
    for code, name, purse, squad, ov in rows:
        c.execute("INSERT OR REPLACE INTO teams(code,name,purse,squad,overseas) VALUES(?,?,?,?,?)", (code, name, purse, squad, ov))

def reset_baseline(rows=None):
    """Wipe mock-auction state (sales, bought players) and restore baseline purses/squads."""
    with conn() as c:
        c.execute("DELETE FROM sales"); c.execute("DELETE FROM squad WHERE source='sale'"); c.execute("UPDATE players SET status='pending'")
        _seed(c, rows or _adjusted(SEED))

def get_teams():
    """Teams with role counts computed from the real squad table (retained + bought), so role need is never a flat guess."""
    with conn() as c:
        rows = [dict(r) for r in c.execute("SELECT * FROM teams ORDER BY code")]
        cnt = {(r[0], r[1]): r[2] for r in c.execute("SELECT team, role, COUNT(*) FROM squad GROUP BY team, role")}
    for t in rows:
        for role in engine.ROLES: t[role.lower()] = cnt.get((t["code"], role), 0)
    return rows

def get_players(status=None):
    q = "SELECT * FROM players" + (" WHERE status=?" if status else "") + " ORDER BY id"
    with conn() as c: return [dict(r) for r in c.execute(q, (status,) if status else ())]

def _role(s):
    s = str(s).lower()
    return "WK" if ("wk" in s or "keep" in s) else "AR" if ("all" in s or s.strip() == "ar") else "BOWL" if "bowl" in s else "BAT"

def _rating(base):  # fallback rating from base-price tier; override with a 'rating' column
    return next(v for k, v in [(200,75),(150,68),(100,60),(75,52),(50,45),(0,38)] if base >= k)

def load_players(df):
    n = 0
    with conn() as c:
        for _, r in df.iterrows():
            base = int(round(float(r["base_cr"]) * 100))
            rating = int(r["rating"]) if "rating" in df and pd.notna(r.get("rating")) else _rating(base)
            ov = int(str(r["country"]).strip().lower() != "india")   # Associate nations count as overseas
            g = lambda k, dflt="": r[k] if k in df.columns and pd.notna(r[k]) else dflt
            n += c.execute("INSERT OR IGNORE INTO players(name,country,role,overseas,base,set_name,rating,age,cu,ipl_team,smat,style,inj,ashes,avail_note,avail_basis) VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
                (r["name"], r["country"], _role(r["role"]), ov, base, g("set"), rating, g("age", None), g("status"), g("ipl2026_team"), g("smat"), g("style"), g("injury_risk", "None"), g("ashes_risk", "None"), g("avail_note"), g("avail_basis"))).rowcount
    return n

def record_sale(pid, code, price, strict=True, reason=""):
    with conn() as c:
        t = dict(c.execute("SELECT * FROM teams WHERE code=?", (code,)).fetchone())
        p = dict(c.execute("SELECT * FROM players WHERE id=?", (pid,)).fetchone())
        errs = engine.validate(t, p, price, strict)
        if errs: return errs
        col = p["role"].lower()
        c.execute(f"UPDATE teams SET purse=purse-?,squad=squad+1,overseas=overseas+?,{col}={col}+1 WHERE code=?", (price, p["overseas"], code))
        c.execute("UPDATE players SET status='sold' WHERE id=?", (pid,))
        c.execute("INSERT INTO sales(player_id,team,price,ts,reason) VALUES(?,?,?,?,?)", (pid, code, price, datetime.datetime.now().isoformat(timespec="seconds"), reason))
        c.execute("INSERT INTO squad(team,name,role,overseas,fragile,note,source) VALUES(?,?,?,?,?,?,'sale')",
                  (code, p["name"], p["role"], p["overseas"], int(p.get("inj") in ("Medium", "High")), p.get("avail_note") or "", ))
    return []

def mark_unsold(pid):
    with conn() as c: c.execute("UPDATE players SET status='unsold' WHERE id=?", (pid,))

def undo_last():
    with conn() as c:
        s = c.execute("SELECT * FROM sales ORDER BY id DESC LIMIT 1").fetchone()
        if not s: return None
        p = dict(c.execute("SELECT * FROM players WHERE id=?", (s["player_id"],)).fetchone()); col = p["role"].lower()
        c.execute(f"UPDATE teams SET purse=purse+?,squad=squad-1,overseas=overseas-?,{col}={col}-1 WHERE code=?", (s["price"], p["overseas"], s["team"]))
        c.execute("UPDATE players SET status='pending' WHERE id=?", (s["player_id"],))
        c.execute("DELETE FROM sales WHERE id=?", (s["id"],))
        c.execute("DELETE FROM squad WHERE id=(SELECT MAX(id) FROM squad WHERE team=? AND name=? AND source='sale')", (s["team"], p["name"]))
        return dict(s) | {"name": p["name"]}

def sales_log():
    with conn() as c:
        return pd.DataFrame([dict(r) for r in c.execute(
            "SELECT s.id,p.name,p.role,p.country,s.team,s.price,s.reason,s.ts FROM sales s JOIN players p ON p.id=s.player_id ORDER BY s.id DESC")])

def set_fragile(sid, flag):
    with conn() as c: c.execute("UPDATE squad SET fragile=? WHERE id=?", (int(flag), sid))

def sales_detail():
    with conn() as c:
        return [dict(r) for r in c.execute("SELECT s.id,s.team,s.price,s.player_id,s.reason,s.ts,p.name,p.role,p.overseas,p.base,p.rating "
                                           "FROM sales s JOIN players p ON p.id=s.player_id ORDER BY s.id")]

def get_squad(team=None):
    with conn() as c: return [dict(r) for r in c.execute("SELECT * FROM squad" + (" WHERE team=?" if team else "") + " ORDER BY id", (team,) if team else ())]

def add_squad(team, name, role, overseas, fragile, note=""):
    with conn() as c: c.execute("INSERT INTO squad(team,name,role,overseas,fragile,note,source) VALUES(?,?,?,?,?,?,'manual')", (team, name, role, int(overseas), int(fragile), note))

def del_squad(sid):
    with conn() as c: c.execute("DELETE FROM squad WHERE id=?", (sid,))
