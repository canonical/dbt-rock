select
    c.customer_id,
    c.customer_name,
    c.email,
    coalesce(o.total_orders, 0) as total_orders,
    coalesce(o.completed_orders, 0) as completed_orders,
    cast(coalesce(o.lifetime_value, 0) as decimal(16, 2)) as lifetime_value,
    o.first_order_date,
    o.last_order_date
from {{ ref('stg_customers') }} as c
left join {{ ref('int_customer_order_metrics') }} as o
    on c.customer_id = o.customer_id
