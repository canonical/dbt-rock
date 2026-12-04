-- Fails if revenue is lost or duplicated across staging, incremental ledger, and mart.
with mart as (
    select sum(lifetime_value) as total from {{ ref('customer_orders') }}
),

staging as (
    select coalesce(sum(o.amount), 0) as total
    from {{ ref('stg_orders') }} as o
    inner join {{ ref('order_statuses') }} as s
        on o.status = s.status
    where s.is_completed
),

ledger as (
    select coalesce(sum(amount), 0) as total
    from {{ ref('completed_order_ledger') }}
)

select
    mart.total as mart_total,
    staging.total as staging_total,
    ledger.total as ledger_total
from mart, staging, ledger
where mart.total <> staging.total
   or mart.total <> ledger.total
