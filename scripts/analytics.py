"""Query the local analytical data product."""
import argparse
import os

from services.ingestion.store import connect


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--db", default=os.getenv("SQLITE_PATH", "var/events.db"))
    args = parser.parse_args()
    db = connect(args.db)
    try:
        rows = db.execute("""SELECT programme_id, COUNT(*) AS events,
            COUNT(DISTINCT CASE WHEN event_type = 'playback_started' THEN viewer_id END) AS viewers,
            SUM(CASE WHEN event_type = 'playback_ended' THEN watch_seconds ELSE 0 END) AS watch_seconds,
            SUM(CASE WHEN event_type = 'playback_error' THEN 1 ELSE 0 END) AS errors
            FROM viewing_events GROUP BY programme_id ORDER BY viewers DESC, programme_id""")
        print("programme_id | events | viewers | watch_seconds | errors")
        for row in rows:
            print(" | ".join(map(str, row)))
    finally:
        db.close()


if __name__ == "__main__":
    main()
