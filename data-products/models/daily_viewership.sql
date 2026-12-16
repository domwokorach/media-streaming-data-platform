select date(timestamp) as viewing_date, programme_id,
       count(distinct if(event_type = 'playback_started', viewer_id, null)) as unique_viewers,
       countif(event_type = 'playback_started') as playback_starts,
       sum(if(event_type = 'playback_ended', watch_seconds, 0)) as watch_seconds,
       countif(event_type = 'playback_error') as playback_errors,
       countif(event_type = 'ad_impression') as ad_impressions
from {{ ref('stg_viewing_events') }}
group by 1, 2
