{% macro count_completed_orders(min_amount=0) -%}
    {% set result = run_query(
        "select count(*) from " ~ ref('completed_order_ledger') ~ " where amount >= " ~ (min_amount | int)
    ) %}
    {% if execute %}
        {% do print("completed_orders_above_threshold=" ~ result.columns[0].values()[0]) %}
    {% endif %}
{%- endmacro %}
