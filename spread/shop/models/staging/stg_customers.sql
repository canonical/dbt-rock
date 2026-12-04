select
    id as customer_id,
    concat(first_name, ' ', last_name) as customer_name,
    lower(email) as email,
    created_at
from {{ source('raw', 'customers') }}
