{{ config(unique_key=['mmsi', 'base_date_time'], on_schema_change='append_new_columns') }}
{{
    optimist.stage_source(
        'noaa',
        'guam_2025',
        deduplicate_by=['mmsi', 'base_date_time'],
        order_by='base_date_time desc',
        incremental_column='base_date_time'
    )
}}
