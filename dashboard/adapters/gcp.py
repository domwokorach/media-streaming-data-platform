"""Google Cloud Monitoring adapter (optional).

Configured only when GCP_PROJECT_ID is set on the dashboard server and the
google-cloud-monitoring library is installed. Credentials come from Application
Default Credentials (for example Workload Identity on Cloud Run); the dashboard never
reads or displays key material. Without configuration every method returns
``unavailable`` measurements.
"""

import os
from datetime import datetime, timedelta, timezone

from dashboard.adapters import Measurement, unavailable

SOURCE = "Cloud Monitoring"
NEEDS = ("GCP_PROJECT_ID", "PUBSUB_SUBSCRIPTION_ID (optional)",
         "the google-cloud-monitoring package")


class CloudMonitoring:
    def __init__(self, project: str | None = None, subscription: str | None = None,
                 client=None):
        self.project = project if project is not None else os.getenv("GCP_PROJECT_ID", "")
        self.subscription = subscription or os.getenv("PUBSUB_SUBSCRIPTION_ID",
                                                      "viewing-events-processing")
        self._client = client

    @property
    def configured(self) -> bool:
        if not self.project:
            return False
        if self._client is not None:
            return True
        try:
            from google.cloud import monitoring_v3  # noqa: F401
        except ImportError:
            return False
        return True

    def _client_or_none(self):
        if self._client is None and self.configured:
            from google.cloud import monitoring_v3

            self._client = monitoring_v3.MetricServiceClient()
        return self._client

    def _latest(self, label: str, metric: str, unit: str, scale: float = 1.0) -> Measurement:
        if not self.configured:
            return unavailable(label, "Cloud Monitoring is not configured.", SOURCE)
        now = datetime.now(timezone.utc)
        request = {
            "name": f"projects/{self.project}",
            "filter": (f'metric.type = "{metric}" AND '
                       f'resource.label.subscription_id = "{self.subscription}"'),
            "interval": {"end_time": now, "start_time": now - timedelta(minutes=10)},
        }
        try:
            series = list(self._client_or_none().list_time_series(request=request))
        except Exception as exc:  # network, permission or API errors
            return unavailable(label, f"Cloud Monitoring query failed ({type(exc).__name__}).",
                               SOURCE)
        if not series or not series[0].points:
            return unavailable(label, "No data points in the last 10 minutes.", SOURCE)
        point = series[0].points[0].value
        value = point.int64_value if point.int64_value else point.double_value
        return Measurement(label, round(value * scale, 1), unit=unit, source=SOURCE,
                           note=f"Latest point for subscription {self.subscription}.")

    def backlog(self) -> Measurement:
        return self._latest("Pub/Sub backlog",
                            "pubsub.googleapis.com/subscription/num_undelivered_messages",
                            "messages")

    def oldest_unacked_age(self) -> Measurement:
        return self._latest("Oldest unacked message",
                            "pubsub.googleapis.com/subscription/oldest_unacked_message_age",
                            "min", scale=1 / 60)
