-- per franchise per auction: how much, on how many players, and how far above base price they paid
select season, team,
       count(*)                                         as buys,
       round(sum(price_cr), 2)                          as spent_cr,
       round(median(price_cr / nullif(base_cr, 0)), 2)  as median_price_over_base,
       round(max(price_cr), 2)                          as biggest_buy_cr,
       round(sum(price_cr) filter (where country <> '' and lower(country) <> 'india') / nullif(sum(price_cr), 0), 3) as overseas_share
from {{ ref('stg_history') }}
where sold and price_cr > 0 and team <> ''
group by season, team
