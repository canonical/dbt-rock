select
    id as order_id,
    customer_id,
    to_date(order_date) as order_date,
    status,
    {{ cents_to_dollars('amount_cents') }} as amount
from {{ source('raw', 'orders') }}
