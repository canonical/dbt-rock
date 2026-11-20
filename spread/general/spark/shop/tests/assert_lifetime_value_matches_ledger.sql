-- Fails if incremental completed_order_ledger diverges from customer_orders.
with mart as (
    select sum(lifetime_value) as total from {{ ref('customer_orders') }}
),

ledger as (
    select coalesce(sum(amount), cast(0 as decimal(16, 2))) as total
    from {{ ref('completed_order_ledger') }}
)

select mart.total as mart_total, ledger.total as ledger_total
from mart
cross join ledger
where mart.total <> ledger.total
