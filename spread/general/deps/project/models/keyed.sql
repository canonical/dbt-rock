select
    {{ dbt_utils.generate_surrogate_key(['id']) }} as key,
    {{ dbt_date.date_part('year', 'current_date') }} as current_year,
    id
from (select 1 as id) as source
