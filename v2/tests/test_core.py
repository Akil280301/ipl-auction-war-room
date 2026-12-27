import os, sys, shutil, tempfile
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__))); sys.path.insert(0, ROOT); os.chdir(ROOT)
import pytest, pandas as pd
import config; config.boot()
import engine as E


def player(overseas=1, base=200, status="pending"): return dict(overseas=overseas, base=base, status=status, role="BAT", rating=80)
def team(purse=5000, squad=18, overseas=3): return dict(code="X", purse=purse, squad=squad, overseas=overseas)


def test_overseas_bid_above_cap_is_legal_and_excess_goes_to_board():
    assert not E.validate(team(), player(), 2520, strict_reserve=False)
    assert E.split_fee(player(), 2520) == (E.OVERSEAS_CAP, 2520 - E.OVERSEAS_CAP)
    assert E.split_fee(player(overseas=0), 2520) == (2520, 0)        # Indian players: no cap


def test_purse_is_still_the_limit():
    assert any("purse" in m.lower() for m in E.validate(team(purse=1000), player(), 2520, strict_reserve=False))


def test_bid_must_be_on_tick_and_above_base():
    assert E.validate(team(), player(), 203)
    assert E.validate(team(), player(base=200), 150)


def test_overseas_limit():
    assert E.validate(team(overseas=E.MAX_OVERSEAS), player(), 300, strict_reserve=False)


@pytest.fixture()
def fresh_db(monkeypatch, tmp_path):
    import db
    monkeypatch.setitem(config.get()["path"], "db", str(tmp_path / "t.db")); db.init(); return db


def test_sale_numbering_restarts_after_reset_and_undo(fresh_db):
    db = fresh_db; pl = [p for p in db.get_players() if p["status"] == "pending"][:3]
    for p in pl[:2]: assert not db.record_sale(p["id"], "MI", 1000, False, "t")
    assert list(db.sales_log().id) == [2, 1]
    db.undo_last(); db.record_sale(pl[2]["id"], "MI", 1000, False, "t"); assert list(db.sales_log().id) == [2, 1]
    db.reset_baseline(); db.record_sale(pl[0]["id"], "MI", 1000, False, "t"); assert list(db.sales_log().id) == [1]


def test_every_pack_loads_and_has_consistent_teams():
    for s in config.slugs():
        d = os.path.join(config.AUCTIONS, s); import json
        j = json.load(open(os.path.join(d, "auction.json"), encoding="utf-8"))
        codes = {t["code"] for t in j["teams"]}
        sq = pd.read_csv(os.path.join(d, "squads.csv")); assert set(sq.team) <= codes, s
        assert j["rules"]["min_squad"] <= j["rules"]["max_squad"]


def test_new_pack_creation_and_cleanup():
    import scripts.new_auction as NA
    d = NA.create("pytest_pack", "Pytest", "TST", teams=["AA", "BB"], purse_cr=10, rules=dict(min_squad=5, max_squad=8),
                  pool_df=pd.DataFrame({"Name": ["a", "b"], "Country": ["India", "X"], "Role": ["bat", "bowl"], "Base_Cr": [.2, .3]}))
    try:
        assert os.path.exists(os.path.join(d, "pool.csv")); assert len(pd.read_csv(os.path.join(d, "pool.csv"))) == 2
    finally: shutil.rmtree(d)


def test_xi_optimiser_respects_rules():
    import ml
    members = [dict(name=f"p{i}", role=r, overseas=int(i % 2 == 0), strength=50 + i) for i, r in enumerate(["WK", "BAT", "BAT", "BAT", "BAT", "AR", "AR", "AR", "BOWL", "BOWL", "BOWL", "BOWL", "BOWL", "BAT"])]
    xi, total = ml._best_xi(members)
    assert len(xi) == 11 and sum(m["overseas"] for m in xi) <= 4 and any(m["role"] == "WK" for m in xi)


def test_price_model_refuses_to_train_on_too_little_data():
    pytest.importorskip("sklearn"); import ml; assert not ml.train_price_model(pd.DataFrame({"price": [1]}))["ok"]


def test_simulation_is_a_probability_and_monotone():
    import ml
    fits = {t: dict(can=True, ceiling=800 + 100 * i) for i, t in enumerate(["A", "B", "C", "D"])}
    s = ml.simulate_auction(fits, dict(base=200), "A", 1000, n=3000)
    probs = [p for _, p in s["curve"]]
    assert all(0 <= p <= 1 for p in probs) and probs == sorted(probs)          # more willingness to pay never lowers the win chance
    assert s["p10"] <= s["p50"] <= s["p90"]


def test_shrinkage_pulls_small_samples_to_the_mean_and_keeps_big_ones():
    import numpy as np, talent
    mu, tau2, s2 = 1.2, 0.09, 3.0
    big, _, wb = talent._shrink(1.6, np.array(2000.0), s2, mu, tau2); small, _, ws = talent._shrink(1.6, np.array(30.0), s2, mu, tau2)
    assert abs(big - 1.6) < abs(small - 1.6) and wb > ws and mu < small < 1.6


def test_data_contracts_reject_bad_rows():
    import schemas
    bad = pd.DataFrame({"team": ["CSK", "CSK"], "name": ["A B", "A B"], "role": ["BAT", "BAT"], "overseas": [0, 0], "status": ["retained", "retained"]})
    with pytest.raises(Exception): schemas.SQUADS.validate(bad, lazy=True)         # duplicate player in a team


def test_history_import_handles_different_layouts_and_is_idempotent():
    import history as H
    a = pd.DataFrame({"Year": [2020, 2020], "Player_Name": ["A", "B"], "Team": ["Mumbai Indians", "Kings XI Punjab"], "Price (INR)": [125000000, 0], "Base Price": ["2 Cr", "20 Lakh"],
                      "Type": ["Batsman", "Bowler"], "Nationality": ["India", "India"], "Status": ["Sold", "Unsold"]})
    c = H.import_csv(a); assert c.attrs["unit"] == "rupees" and c.loc[0, "price_cr"] == 12.5 and c.loc[0, "team"] == "MI" and list(c.sold) == [True, False]
    b = pd.DataFrame({"season": ["IPL 2021"], "player": ["C"], "team": ["CSK"], "sold_price": ["₹ 3.2 Cr"], "base_price": ["1 Cr"]}); d = H.import_csv(b); assert d.loc[0, "price_cr"] == 3.2
    m = H.merge(c, d); assert len(m) == 3 and len(H.merge(m, c)) == 3 and len(H.merge(m, d)) == 3        # re-uploading changes nothing


def test_history_estimate_and_backtest_do_not_peek_at_the_future():
    import history as H, numpy as np
    rng = np.random.default_rng(0); rows = [dict(season=y, player=f"p{y}{i}", team="MI", price_cr=0.5 * m, base_cr=0.5, role="BAT", country="India", sold=True)
                                            for y in range(2018, 2025) for i, m in enumerate(rng.integers(2, 6, 30))]
    D = pd.DataFrame(rows); assert H.estimate(D, 0.5, "BAT", False, before=2018) is None            # nothing earlier than the first season
    assert 1.0 <= H.estimate(D, 0.5, "BAT", False)["price"] <= 3.0 and H.backtest(D)["season"] == 2024


def test_history_kaggle_layout_year_in_filename_usd_and_indian_commas():
    import pandas as pd, history as H
    a = pd.DataFrame({"": [0, 1], "Name": ["Glenn Maxwell ", "Quinton De Kock"], "Price in $": ["1,000,000", "20,000"], "Role": ["All-Rounder", "Wicket Keeper"], "TeamName": ["Mumbai Indians", " Sunrisers Hyderabad"]})
    b = pd.DataFrame({"": [0, 1], "Name": ["Glenn  Maxwell", "Rishabh Pant"], "Nationality": ["Overseas", "Indian"], "BasePrices in Rs": ["2,00,00,000 ", "2,00,00,000 "],
                      "Winning Bid in Rs": ["4,20,00,000 ", "27,00,00,000 "], "TeamName": [" Punjab Kings", " Lucknow Super Giants"], "Capped/UnCapped": ["Capped", "Capped"]})
    t, rep = H.import_files([("IPL_Auction_2013_Sold_Player.csv", a), ("IPL_Auction_2025_Sold_Player.csv", b)])
    assert set(t.season) == {2013, 2025} and rep.loc[0, "money"] == "usd"
    m13 = t[(t.season == 2013) & t.player.str.contains("Maxwell")].iloc[0]; assert abs(m13.price_cr - 5.4) < 1e-6 and m13.team == "MI"
    m25 = t[(t.season == 2025) & t.player.str.contains("Maxwell")].iloc[0]; assert abs(m25.price_cr - 4.2) < 1e-6 and abs(m25.base_cr - 2.0) < 1e-6 and m25.country == "Overseas"
    assert m25.role == "AR"                                     # role copied from his 2013 row
    assert t[t.player == "Rishabh Pant"].iloc[0].country == "India"   # 'Indian' -> home country, not overseas
    assert len(H.merge(t, t)) == len(t)                         # idempotent
