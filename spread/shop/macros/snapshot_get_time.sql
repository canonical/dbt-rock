{# Match raw.customers.created_at (timestamptz) so check_time_data_types does
   not warn under --warn-error. #}
{% macro postgres__snapshot_get_time() -%}
    {{ current_timestamp() }}
{%- endmacro %}
