"""Auction packs. Everything that differs between auctions lives in auctions/<slug>/ (auction.json + CSVs).
Shared across auctions (player stats, photos, coach history) lives in data/.

Active pack: env AUCTION, else the line in auctions/active.txt, else the first folder found.
"""
import json, os

ROOT = os.path.dirname(os.path.abspath(__file__))
AUCTIONS = os.path.join(ROOT, "auctions")
DEFAULT_RULES = dict(min_squad=18, max_squad=25, max_overseas=8, overseas_fee_cap=1800, home_country="India", min_base=30, tick=5, value_ceiling=1800, base_size=22,
                     role_targets={"BAT": 6, "WK": 3, "AR": 5, "BOWL": 8}, proven_targets={"BAT": 4, "WK": 2, "AR": 3, "BOWL": 5}, proven_matches=15)
_cfg = {}


def slugs():
    return sorted(d for d in os.listdir(AUCTIONS) if os.path.exists(os.path.join(AUCTIONS, d, "auction.json"))) if os.path.isdir(AUCTIONS) else []


def active_slug():
    s = os.environ.get("AUCTION", "").strip()
    f = os.path.join(AUCTIONS, "active.txt")
    if not s and os.path.exists(f): s = open(f).read().strip()
    return s if s in slugs() else (slugs() or [""])[0]


def get():
    """Config dict for the active auction (cached): rules, teams, notes, absolute file paths in cfg['path'][key]."""
    slug = active_slug()
    if _cfg.get("slug") != slug:
        d = os.path.join(AUCTIONS, slug)
        j = json.load(open(os.path.join(d, "auction.json"), encoding="utf-8"))
        rules = {**DEFAULT_RULES, **j.get("rules", {})}
        files = j.get("files", {})
        paths = {k: os.path.join(d, v) for k, v in files.items()}
        paths["db"] = os.path.join(d, "auction.db")
        shared = {k: os.path.join(ROOT, "data", v) for k, v in dict(stats="player_season_stats.csv", overrides="name_overrides.csv", images="player_images.csv",
                                                                      history="coach_history.csv", review="stats_match_review.csv").items()}
        _cfg.clear(); _cfg.update(slug=slug, dir=d, name=j.get("name", slug), league=j.get("league", ""), date=j.get("date", ""), venue=j.get("venue", ""),
                                  rtm=bool(j.get("rtm", False)), rules=rules, teams=j.get("teams", []), notes=j.get("notes", []), path=paths, shared=shared)
    return _cfg


def set_active(slug):
    """Make `slug` the active auction (server-wide: it is stored in auctions/active.txt)."""
    if slug in slugs():
        open(os.path.join(AUCTIONS, "active.txt"), "w").write(slug + "\n"); _cfg.clear()


def boot():
    """Push the active auction's rules into engine/advisor. Call once at start-up (app.py does)."""
    import engine, advisor
    r = get()["rules"]; engine.configure(r); advisor.PROVEN_IPL = r["proven_matches"]
    return get()
