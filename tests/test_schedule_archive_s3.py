import json

import pytest

from services.tv.archive import S3ScheduleArchive


class FakeS3:
    def __init__(self):
        self.objects = {}

    def put_object(self, Bucket, Key, Body, ContentType):
        self.objects[Key] = Body

    def get_paginator(self, name):
        outer = self

        class P:
            def paginate(self, Bucket, Prefix):
                yield {"Contents": [{"Key": k} for k in sorted(outer.objects) if k.startswith(Prefix)]}
        return P()

    def get_object(self, Bucket, Key):
        class B:
            def read(_):
                return self.objects[Key]
        return {"Body": B()}


def slice_(kind, day, country="GB"):
    return {"kind": kind, "country": country, "schedule_date": day, "items": 1, "fetched_at": "2026-12-20T10:00:00Z", "payload": json.dumps({"programmes": [], "episodes": []})}


def test_round_trip_is_windowed_and_replaces_the_same_day():
    s3 = FakeS3()
    a = S3ScheduleArchive("b", "tv/schedule", client=s3)
    a.write_schedule_slices([slice_("tv", "2026-12-01"), slice_("tv", "2026-12-05"), slice_("streaming", "2026-12-05")])
    a.write_schedule_slices([slice_("tv", "2026-12-05")])
    assert len(s3.objects) == 3
    got = a.read_schedule_slices("2026-12-02", "2026-12-31")
    assert {(g["kind"], g["schedule_date"]) for g in got} == {("tv", "2026-12-05"), ("streaming", "2026-12-05")}


def test_keys_reject_traversal():
    a = S3ScheduleArchive("b", client=FakeS3())
    with pytest.raises(ValueError):
        a.write_schedule_slices([slice_("../x", "2026-12-01")])
