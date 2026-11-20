with orders as (
    select
        o.customer_id,
        o.order_date,
        o.amount,
        s.is_completed
    from {{ ref('stg_orders') }} as o
    inner join {{ ref('order_statuses') }} as s
        on o.status = s.status
)

select
    c.customer_id,
    c.customer_name,
    c.email,
    count(o.customer_id) as total_orders,
    count(*) filter (where o.is_completed) as completed_orders,
    cast(coalesce(sum(o.amount) filter (where o.is_completed), 0) as decimal(16, 2)) as lifetime_value,
    min(o.order_date) as first_order_date,
    max(o.order_date) as last_order_date
from {{ ref('stg_customers') }} as c
left join orders as o
    on c.customer_id = o.customer_id
group by c.customer_id, c.customer_name, c.email
