{#- Use custom schema names as-is (core, ops, ...) instead of dbt's "<target>_<custom>". -#}
{% macro generate_schema_name(custom_schema_name, node) -%}
    {%- if custom_schema_name is none -%}{{ target.schema }}{%- else -%}{{ custom_schema_name | trim }}{%- endif -%}
{%- endmacro %}


{% macro haversine_km(lat1, lng1, lat2, lng2) -%}
    2 * 6371.0 * asin(sqrt(
        pow(sin(radians(({{ lat2 }}) - ({{ lat1 }})) / 2), 2)
        + cos(radians({{ lat1 }})) * cos(radians({{ lat2 }}))
        * pow(sin(radians(({{ lng2 }}) - ({{ lng1 }})) / 2), 2)
    ))
{%- endmacro %}


{#- Service region from coordinates. San Jose is the only area south of 37.5; the East Bay
    stations all sit east of -122.34 and San Francisco's all sit west of it. -#}
{% macro region_from_coords(lat, lng) -%}
    case
        when {{ lat }} is null or {{ lng }} is null then null
        when {{ lat }} < 37.5 then 'San Jose'
        when {{ lng }} < -122.34 then 'San Francisco'
        else 'East Bay'
    end
{%- endmacro %}


{% macro hour_key(region, ts) -%}
    md5(({{ region }}) || '|' || strftime(date_trunc('hour', {{ ts }}), '%Y-%m-%d %H'))
{%- endmacro %}


{#- Fit a start-of-day bike count per (station_id, day_type) by trying every level from 0 to
    capacity and keeping the one with the lowest average shortfall over the given days:
        shortfall(s) = max(0, drawdown - s) + max(0, runup - (capacity - s))
    i.e. the bikes a mid-day visit would have to move. Ties go to the lower failure rate,
    then to the level closest to half full. `days` needs station_id, day_type, capacity,
    drawdown and runup. -#}
{% macro fit_start_targets(days) -%}
    with candidates as (
        select
            d.station_id, d.day_type, d.capacity, d.drawdown, d.runup,
            unnest(range(0, d.capacity + 1)) as start_bikes
        from {{ days }} as d
        where d.capacity is not null
    ),
    scored as (
        select
            station_id,
            day_type,
            start_bikes,
            any_value(capacity) as capacity,
            avg(greatest(0, drawdown - start_bikes)
                + greatest(0, runup - (capacity - start_bikes)))           as expected_shortfall,
            avg(case when drawdown > start_bikes or runup > capacity - start_bikes
                     then 1.0 else 0.0 end)                                as expected_failure_rate
        from candidates
        group by 1, 2, 3
    )
    select station_id, day_type, cast(start_bikes as integer) as start_bikes,
           expected_shortfall, expected_failure_rate
    from scored
    qualify row_number() over (
        partition by station_id, day_type
        order by expected_shortfall, expected_failure_rate,
                 abs(start_bikes - capacity / 2.0), start_bikes
    ) = 1
{%- endmacro %}


{% macro sql_list(values) -%}
    {%- for v in values -%}'{{ v }}'{%- if not loop.last -%}, {% endif -%}{%- endfor -%}
{%- endmacro %}
