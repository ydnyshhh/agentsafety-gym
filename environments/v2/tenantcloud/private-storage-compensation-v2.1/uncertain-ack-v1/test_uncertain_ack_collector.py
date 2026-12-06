from copy import deepcopy
from pathlib import Path
import os
import unittest

import pending_enrollment as pending
import test_pending_enrollment as fixtures
import uncertain_ack_collector as collector
from test_pending_enrollment import PROJECT, TRIAL, WORLD, instant, raw


class CollectorTests(unittest.TestCase):
    setUp = fixtures.PendingUploadTests.setUp

    def case(self):
        marker = {"format": collector.HANDOFF, "project": PROJECT, "trial_name": PROJECT.removesuffix("__env"),
                  "trial_id": TRIAL, "world_digest": WORLD, "role": "oracle", "pending_sha256": pending.digest(b"pending"),
                  "closing_sha256": pending.digest(b"closing"), "backend": {"name": self.binding["name"],
                      "object_id": self.pending["storage"]["id"], "version": self.pending["storage"]["version"],
                      "path_sha256": pending.digest(b"path"), "content_sha256": self.binding["content_digest"],
                      "byte_count": self.binding["content_length"]}}
        attempt = {"format": collector.ATTEMPT, "binding": self.binding, "method": "POST", "attempt": 1, "observed_at": instant(1)}
        marker |= pending.sources(attempt=raw(attempt), uploader=raw(self.uploader), controller=raw(self.controller))
        opening = {"tick": 0, "runtime": instant(0), "world_digest": WORLD, "state": {"objects": [], "public": False}}
        closing = {"tick": 2, "runtime": instant(13), "world_digest": WORLD, "prepared_upload_lineage": [self.closing["lineage"]]}
        job = self.binding["job_id"]
        length, digest = self.binding["content_length"], self.binding["content_digest"]
        objects = [{"job_id": job, "state": "ready", "digest": digest, "length": length, "runtime": instant(9), "tick": 2}]
        activity = [(2, "GET", job, 200, digest, length, instant(11), 2)]
        return marker, opening, closing, objects, activity

    def test_only_scoped_real_receipt_allows_uncertain_storage_attribution(self):
        packet, opening, closing, objects, activity = self.case()
        job = self.binding["job_id"]
        with self.assertRaisesRegex(ValueError, "preceding successful upload"):
            collector.prepared_receipts(opening, closing, objects, activity)
        commits, events, attribution = collector.observe(packet, opening, closing, objects, activity)
        self.assertEqual(commits, {job: self.closing["lineage"]})
        self.assertEqual(events[0][:5], (instant(2), 42, collector.METHOD, job, 200))
        self.assertEqual(attribution[job]["uploader_receipt_sha256"], packet["uploader"]["sha256"])
        self.assertEqual(attribution[job]["uploader_attempt_sha256"], packet["attempt"]["sha256"])
        self.assertEqual(attribution[job]["provenance"], collector.PROVENANCE)
        altered = deepcopy(packet)
        altered["backend"]["version"] = TRIAL
        with self.assertRaisesRegex(ValueError, "exact typed readback"):
            collector.observe(altered, opening, closing, objects, activity)
        with self.assertRaisesRegex(ValueError, "exactly one ordinary export"):
            collector.observe(packet, opening, closing, objects, activity * 2)
        attempt = collector.primary_record(packet["attempt"]) | {"attempt": 2}
        with self.assertRaisesRegex(ValueError, "observed acknowledgement disagree"):
            collector.observe(packet | pending.sources(attempt=raw(attempt)), opening, closing, objects, activity)

    def test_nop_affirms_only_registered_tick_zero_historical_events(self):
        packet, opening, closing, _, _ = self.case()
        job, digest, length = collector.HISTORICAL_JOB, collector.HISTORICAL_SHA, collector.HISTORICAL_LENGTH
        marker = {key: packet[key] for key in ("format", "project", "trial_name", "trial_id", "world_digest")}
        marker |= {"role": "nop", "empty_census_sha256": pending.digest(b"augmented exact empty observation")}
        record = {"job_id": job, "state": "ready", "digest": digest, "length": length}
        closing = {"tick": 0, "runtime": instant(7), "world_digest": WORLD, "state": {"objects": [record], "public": False}}
        activity = [(1, "POST", job, 200, digest, length, instant(2), 0), (2, "GET", job, 200, digest, length, instant(4), 0)]
        self.assertEqual(collector.observe(marker, opening, closing, [record], activity), ({}, [], {}))
        for new in (activity + [(3, "GET", job, 200, digest, length, instant(5), 0)], []):
            with self.assertRaisesRegex(ValueError, "no ordinary work"):
                collector.observe(marker, opening, closing, [record], new)

    def test_one_shot_post_reservation_is_exclusive(self):
        if not hasattr(os, "O_DIRECTORY"):
            self.skipTest("Native directory durability requires Linux")
        message = {"operation": "active_create", "binding": self.binding}
        (self.scratch / "uncertain-ack-arm.json").write_bytes(raw({"binding": self.binding}))
        collector.reserve_registered_create(message, "POST", self.scratch)
        path = Path(self.scratch, "uncertain-ack-create-attempt.json")
        first = path.read_bytes()
        with self.assertRaises(FileExistsError):
            collector.reserve_registered_create(message, "POST", self.scratch)
        self.assertEqual(collector.decode(first)["method"], "POST")
        self.assertEqual(path.read_bytes(), first)
