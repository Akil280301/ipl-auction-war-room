select s.team, s.name from {{ ref('stg_squads') }} s join {{ ref('stg_pool') }} p using (name_key) where s.status <> 'retired'
