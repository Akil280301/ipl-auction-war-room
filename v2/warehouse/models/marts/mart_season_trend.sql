-- season-by-season batting trend with the change versus the previous season (window function)
with s as (
    select player_id, season,
           sum(matches) as matches,
           round(100.0 * sum(bat_runs) / nullif(sum(bat_balls), 0), 1) as strike_rate,
           round(sum(bat_runs) * 1.0 / nullif(sum(outs), 0), 1)        as bat_avg
    from {{ ref('stg_season') }}
    group by player_id, season
)
select *, bat_avg - lag(bat_avg) over (partition by player_id order by season) as avg_change
from s
