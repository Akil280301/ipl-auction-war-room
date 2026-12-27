-- how much of the pool has a stats record (joins the auction pool to the stats file by normalised name)
select p.role,
       count(*)                                                         as players,
       count(*) filter (where c.player is not null)                     as with_stats,
       round(100.0 * count(*) filter (where c.player is not null) / count(*), 1) as pct_with_stats
from {{ ref('stg_pool') }} p
left join (select distinct lower(trim(player)) as name_key, player from {{ ref('mart_player_career') }}) c using (name_key)
group by p.role
