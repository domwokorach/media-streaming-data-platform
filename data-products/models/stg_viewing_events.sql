-- At-least-once event delivery: deduplicate by immutable application event ID.
select *
from {{ source('media_raw', 'viewing_events') }}
qualify row_number() over (partition by event_id order by timestamp desc, to_json_string(struct(event_type, viewer_id, programme_id, device_type, region, watch_seconds, schema_version)) desc) = 1
