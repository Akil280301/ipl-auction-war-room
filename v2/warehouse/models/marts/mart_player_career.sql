-- one row per player: career totals and rates across every competition in the stats file
select player_id,
       any_value(player)                                              as player,
       count(distinct comp || season)                                 as player_seasons,
       sum(matches)                                                   as matches,
       sum(bat_runs)                                                  as runs,
       sum(bat_balls)                                                 as balls,
       round(100.0 * sum(bat_runs) / nullif(sum(bat_balls), 0), 1)    as strike_rate,
       sum(wkts)                                                      as wickets,
       round(sum(bowl_runs) * 1.0 / nullif(sum(overs_bowled), 0), 2)  as economy
from {{ ref('stg_season') }}
group by player_id
