-- singular test: a batter cannot average more than 6 runs a ball. Returns offending rows (test passes when empty).
select * from {{ ref('stg_season') }} where bat_balls > 0 and bat_runs > 6 * bat_balls
