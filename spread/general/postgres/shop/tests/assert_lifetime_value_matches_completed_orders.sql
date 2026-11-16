-- Fails if revenue is lost or duplicated between staging and the mart.
with mart as (
    select sum(lifetime_value) as total from {{ ref('customer_orders') }}
),

staging as (
    select coalesce(sum(o.amount), 0) as total
    from {{ ref('stg_orders') }} as o
    inner join {{ ref('order_statuses') }} as s
        on o.status = s.status
    where s.is_completed
)

select mart.total as mart_total, staging.total as staging_total
from mart, staging
where mart.total <> staging.total
