"""GCP and GitHub adapters with mocked clients; no network or cloud resources are used."""

import io
import json
from types import SimpleNamespace
from urllib.error import HTTPError, URLError

import pytest

from dashboard.adapters.gcp import CloudMonitoring
from dashboard.adapters.github import GitHubActions, GitHubError


class FakeMonitoring:
    def __init__(self, value=None, error=None):
        self.value, self.error, self.requests = value, error, []

    def list_time_series(self, request):
        self.requests.append(request)
        if self.error:
            raise self.error
        if self.value is None:
            return []
        point = SimpleNamespace(value=SimpleNamespace(int64_value=self.value, double_value=0.0))
        return [SimpleNamespace(points=[point])]


def test_cloud_monitoring_unconfigured_returns_unavailable(monkeypatch):
    monkeypatch.delenv("GCP_PROJECT_ID", raising=False)
    monitoring = CloudMonitoring()
    assert not monitoring.configured
    backlog = monitoring.backlog()
    assert not backlog.available and "not configured" in backlog.note


def test_cloud_monitoring_reads_latest_point():
    client = FakeMonitoring(value=420)
    monitoring = CloudMonitoring("demo-project", "events-sub", client=client)
    backlog = monitoring.backlog()
    assert backlog.available and backlog.value == 420 and backlog.unit == "messages"
    age = monitoring.oldest_unacked_age()
    assert age.value == 7.0 and age.unit == "min"
    request = client.requests[0]
    assert request["name"] == "projects/demo-project"
    assert 'subscription_id = "events-sub"' in request["filter"]


@pytest.mark.parametrize("client,reason", [
    (FakeMonitoring(value=None), "No data points"),
    (FakeMonitoring(error=PermissionError("denied")), "query failed (PermissionError)"),
])
def test_cloud_monitoring_failures_are_unavailable(client, reason):
    measurement = CloudMonitoring("demo-project", client=client).backlog()
    assert not measurement.available and reason in measurement.note


def _response(payload):
    class Response(io.BytesIO):
        def __enter__(self):
            return self

        def __exit__(self, *args):
            return False

    return Response(json.dumps(payload).encode())


def test_github_unconfigured_and_invalid_repository(monkeypatch):
    monkeypatch.delenv("PLATFORM_GITHUB_REPOSITORY", raising=False)
    assert not GitHubActions().configured
    assert not GitHubActions("not a repo").configured
    with pytest.raises(GitHubError, match="not configured"):
        GitHubActions("").runs()


def test_github_runs_are_parsed_and_token_is_sent_only_as_header():
    seen = {}

    def opener(request, timeout):
        seen["url"], seen["auth"], seen["timeout"] = (request.full_url,
                                                      request.get_header("Authorization"), timeout)
        return _response({"workflow_runs": [{
            "id": 7, "name": "CI", "status": "completed", "conclusion": "success",
            "head_sha": "a" * 40, "head_branch": "master", "event": "push",
            "created_at": "2026-12-16T10:00:00Z", "updated_at": "2026-12-16T10:05:00Z",
            "html_url": "https://github.com/o/r/actions/runs/7"}]})

    github = GitHubActions("owner/repo", token="ghp_secret", opener=opener)
    runs = github.runs(limit=500, workflow_file="provision-data-product.yml")
    assert runs[0].conclusion == "success" and runs[0].url.endswith("/runs/7")
    assert seen["url"] == ("https://api.github.com/repos/owner/repo/actions/workflows/"
                           "provision-data-product.yml/runs?per_page=100")
    assert seen["auth"] == "Bearer ghp_secret" and seen["timeout"] == 5
    assert "ghp_secret" not in repr(runs)


@pytest.mark.parametrize("error,message", [
    (HTTPError("u", 403, "rate limited", {}, None), "HTTP 403"),
    (URLError("offline"), "unreachable"),
])
def test_github_errors_are_reported_without_detail(error, message):
    def opener(request, timeout):
        raise error

    with pytest.raises(GitHubError, match=message):
        GitHubActions("owner/repo", opener=opener).runs()


def test_github_rejects_unsafe_workflow_names():
    with pytest.raises(GitHubError, match="invalid workflow"):
        GitHubActions("owner/repo", opener=lambda *a, **k: None).runs(workflow_file="../x")
