select
    o.customer_id,
    count(*) as total_orders,
    count(*) filter (where s.is_completed) as completed_orders,
    coalesce(sum(o.amount) filter (where s.is_completed), 0) as lifetime_value,
    min(o.order_date) as first_order_date,
    max(o.order_date) as last_order_date
from {{ ref('stg_orders') }} as o
inner join {{ ref('order_statuses') }} as s
    on o.status = s.status
group by o.customer_id
