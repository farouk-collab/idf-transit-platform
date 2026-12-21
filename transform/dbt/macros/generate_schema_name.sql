-- Schémas lisibles : staging, intermediate, marts, ml (au lieu de analytics_staging…).
{% macro generate_schema_name(custom_schema_name, node) -%}
    {{ custom_schema_name if custom_schema_name is not none else target.schema }}
{%- endmacro %}
