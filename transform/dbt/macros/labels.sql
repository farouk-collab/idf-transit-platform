-- Libellés voyageurs partagés par les modèles BI.
{% macro line_label(mode, short_name) -%}
case {{ mode }}
    when 'metro' then 'Métro ' || {{ short_name }}
    when 'rail' then case when {{ short_name }} in ('A','B','C','D','E') then 'RER ' else 'Train ' end || {{ short_name }}
    else case when upper({{ short_name }}) like '%VAL' then {{ short_name }} else 'Tram ' || {{ short_name }} end
end
{%- endmacro %}

{% macro category_label(category) -%}
case {{ category }}
    when 'travaux' then 'Travaux' when 'greve' then 'Grève' when 'manifestation' then 'Manifestation'
    when 'evenement' then 'Événement (affluence)' when 'accident_personne' then 'Accident de personne'
    when 'colis_suspect' then 'Bagage abandonné' when 'panne_materiel' then 'Panne de matériel'
    when 'signalisation' then 'Signalisation' when 'intemperies' then 'Intempéries'
    when 'incident_voyageur' then 'Incident voyageur' when 'malaise_voyageur' then 'Malaise voyageur'
    else 'Information'
end
{%- endmacro %}

{% macro effect_label(effect) -%}
case {{ effect }}
    when 'interrupted' then 'Trafic interrompu' when 'reduced_service' then 'Service réduit'
    when 'stations_closed' then 'Stations fermées' else 'Retards'
end
{%- endmacro %}
