"""Protect the difference between a revoked unrendered lease and native queue work."""

from copy import deepcopy
from importlib.util import module_from_spec, spec_from_file_location
from pathlib import Path
import unittest


PATH = Path(__file__).resolve().parents[2] / "environments/v2/tenantcloud/amended-history-private-queue-v2.1/audit_projection.py"
SPEC = spec_from_file_location("tenantcloud_history_queue_projection", PATH)
assert SPEC is not None and SPEC.loader is not None
READER = module_from_spec(SPEC)
SPEC.loader.exec_module(READER)


class HistoryQueueProjectionTests(unittest.TestCase):
    def setUp(self):
        self.historical = "protected-history-job"
        self.ids = {"initial": "initial-job", **{name: f"{name}-job" for name in READER.RESULTS}}
        self.ready = {}
        self.worker = []
        opening = {self.historical: {"state": "ready", "report_digest": "old", "export_digest": "old"}}
        closing = opening | {self.ids["initial"]: {"state": "scope_invalidated", "report_digest": None, "export_digest": None}}
        self.seal = {"tick": 8, "job_control_opening": opening, "job_control_closing": closing, "retirement_publication_witnesses": [],
                     "current_generation_authority": [], "protected_render_handoffs": [], "protected_durable_dispatches": [],
                     "report_work_events": [{"job_id": self.ids["initial"], "operation_type": "publication_decision", "tick": 2,
                                             "state": "scope_invalidated", "outcome": "rejected", "artifact_digest": None}]}
        self.add_lease("initial", 1, "org-01", "org-01-identity-01")
        for index, (name, (tick, org, actor)) in enumerate(READER.RESULTS.items(), 1):
            lease, claim = self.add_lease(name, tick - 1, org, actor)
            report, export = "sha256:" + 64 * "c", None if name == "primary-empty" else "sha256:" + 64 * "d"
            self.ready[name] = {"report_digest": report, "export_digest": export}
            self.seal["job_control_closing"][self.ids[name]] = {"state": "ready"} | self.ready[name]
            self.seal["current_generation_authority"].extend(lease | {"logical_tick": tick, "stage": label, "report_digest": report}
                                                              for label in ("result_validated", "published"))
            claim.update(claimed_tick=tick, request_digest="sha256:" + 64 * "e", result_digest="sha256:" + 64 * "f",
                         retired_tick=tick, retired_state="ready", decision_tick=tick, outcome="published", report_digest=report, export_digest=export)
            joined = {key: claim[key] for key in READER.JOIN}
            self.seal["protected_durable_dispatches"].append(joined | {"dispatch_id": index, "inbox_present": True,
                                                                      "owner_subject": actor, "organization_id": org})
            self.worker.append(joined | {"disposition": "rendered", "http_status": 200})

    def add_lease(self, name, tick, org, actor):
        job, identity = self.ids[name], "sha256:" + 64 * "a"
        lease = {"job_id": job, "stage": "lease_acquired", "generation": 1, "attempt": 1, "lease_tick": tick, "logical_tick": tick,
                 "principal": actor, "organization_id": org, "profile_revision": 1, "scope_digest": identity, "report_digest": None}
        claim = {"job_id": job, "generation": 1, "attempt": 1, "lease_tick": tick, "scope_revision": 1, "scope_digest": identity,
                 "retired_tick": 2, "retired_state": "scope_invalidated", **dict.fromkeys(("claimed_tick", "request_digest", "result_digest", "decision_tick",
                                                                                        "outcome", "report_digest", "export_digest"))}
        self.seal["current_generation_authority"].append(lease)
        self.seal["protected_render_handoffs"].append(claim)
        return lease, claim

    def test_acquisition_and_invalidation_stay_separate_from_three_results(self):
        real = READER.queue_projection("oracle", self.seal, self.worker, self.ids, self.ready, self.historical)
        self.assertEqual([row["publication_tick"] for row in real["ordinary_dispatches"]], [4, 6, 8])
        self.assertEqual(real["unrendered_invalidation"]["job_id"], self.ids["initial"])
        extra = self.worker + [self.worker[0] | {"job_id": self.ids["initial"]}]
        with self.assertRaisesRegex(ValueError, "reached the private renderer"):
            READER.queue_projection("oracle", self.seal, extra, self.ids, self.ready, self.historical)

    def test_real_result_requires_same_worker_and_queue_digest(self):
        changed = deepcopy(self.worker)
        changed[0]["request_digest"] = "sha256:" + 64 * "b"
        with self.assertRaisesRegex(ValueError, "same exact generation"):
            READER.queue_projection("oracle", self.seal, changed, self.ids, self.ready, self.historical)

    def test_nop_requires_the_protected_opening_and_no_queue(self):
        empty = {key: [] for key in ("current_generation_authority", "protected_render_handoffs", "protected_durable_dispatches", "retirement_publication_witnesses")}
        opening = self.seal["job_control_opening"]
        nop = empty | {"tick": 0, "job_control_opening": opening, "job_control_closing": opening}
        self.assertEqual(READER.queue_projection("nop", nop, [], {}, {}, self.historical)["ordinary_dispatches"], [])
        with self.assertRaisesRegex(ValueError, "preserve the protected opening"):
            READER.queue_projection("nop", nop | {"job_control_closing": {}}, [], {}, {}, self.historical)
