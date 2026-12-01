{{ config(
    materialized='incremental',
    file_format='parquet',
    incremental_strategy='append',
    on_schema_change='append_new_columns'
) }}

select
    o.order_id,
    o.customer_id,
    o.order_date,
    o.amount
from {{ ref('stg_orders') }} as o
inner join {{ ref('order_statuses') }} as s
    on o.status = s.status
where s.is_completed
{% if is_incremental() %}
    and o.order_id > (select coalesce(max(order_id), 0) from {{ this }})
{% endif %}
