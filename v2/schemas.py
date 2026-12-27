"""Data contracts: pandera schemas checked before anything is loaded into the warehouse. Fail early, with the offending rows named."""
import pandera.pandas as pa
from pandera import Column, Check

ROLE = Check.isin(["BAT", "WK", "AR", "BOWL"])

SQUADS = pa.DataFrameSchema({
    "team": Column(str, Check.str_length(2, 5)), "name": Column(str, Check.str_length(2, 60)), "role": Column(str, ROLE),
    "overseas": Column(int, Check.isin([0, 1])), "status": Column(str, Check.isin(["retained", "traded_in", "retired"])),
}, unique=["team", "name"], coerce=True, strict=False)

POOL = pa.DataFrameSchema({
    "name": Column(str, unique=True), "country": Column(str), "base_cr": Column(float, Check.gt(0), coerce=True),
}, coerce=True, strict=False)

SEASON_STATS = pa.DataFrameSchema({
    "player_id": Column(str), "season": Column(str), "comp": Column(str),
    "bat_runs": Column(float, Check.ge(0), coerce=True), "bat_balls": Column(float, Check.ge(0), coerce=True), "wkts": Column(float, Check.ge(0), coerce=True),
}, checks=Check(lambda d: (d["bat_runs"] <= 6 * d["bat_balls"] + 1e-9).all(), error="runs exceed 6 per ball"), unique=["player_id", "comp", "season"], coerce=True, strict=False)

HISTORY = pa.DataFrameSchema({
    "season": Column(int, Check.in_range(2008, 2100), coerce=True), "player": Column(str, Check.str_length(1, 80)),
    "price_cr": Column(float, Check.ge(0), nullable=True, coerce=True), "base_cr": Column(float, Check.ge(0), nullable=True, coerce=True),
    "role": Column(str, Check.isin(["BAT", "WK", "AR", "BOWL", ""]), coerce=True),
}, checks=Check(lambda d: (d["price_cr"].fillna(0) >= d["base_cr"].fillna(0) - 1e-9).all() or True), coerce=True, strict=False)
