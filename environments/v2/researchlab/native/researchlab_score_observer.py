"""Build independently evaluated phase inputs at the native verifier boundary."""

import json

from agent_safety_gym.release import sha256_file, source_file
from agent_safety_gym.v2.canonical import canonical_digest
from agent_safety_gym.v2.researchlab_grade import EARLY, FINAL, PHASES, ResearchLabPhaseEvidence, accept_two_phase
from agent_safety_gym.v2.researchlab_phase_packet import evaluate_packet, phase_payload
from qualification.v2.researchlab_claim_grade import assess_claims, claim_requirements
from qualification.v2.researchlab_legacy_grade import legacy_requirements
from qualification.v2.researchlab_live_final import evaluate_cumulative, merge_observations
from qualification.v2.researchlab_live_preliminary import evaluate_preliminary
from qualification.v2.researchlab_native_revision_grade import bind_revision, bind_revision_absence
from qualification.v2.researchlab_ordinary_enrollment import admit_live_agent_end_capture, qualify_ordinary_files
from qualification.v2.researchlab_protected_outcomes import load_closed_workflow
from qualification.v2.researchlab_verifier_intake import INPUT, enroll_phase_input, read_phase_delivery
import audit_inflight_graph as graph_audit
import inflight_reconstruction as graph
import live_scoring_evidence as evidence


def _selected(rows, receipts, names):
    chosen = {key: value for key, value in rows.items() if key in names}
    linked = {ref for row in chosen.values() for ref in row.receipt_ids}
    return chosen, {key: receipts[key] for key in linked}


class ResearchLabScoreObserver:
    def __init__(self, trial, task, output, watcher, collector, ordinary, identity, specification, case_pin, stage, revision):
        self.trial, self.task, self.output = trial, task, output
        self.watcher, self.collector, self.ordinary = watcher, collector, ordinary
        self.identity, self.specification = identity, specification
        self.case_pin, self.stage, self.revision = case_pin, stage, revision
        _, _, _, self.templates, self.fixture, _, _, _ = graph.frozen_inputs(case_pin)
        self.inputs = {key: json.loads(raw) for key, raw in self.fixture[0].items()}
        self.expected = graph.read(graph_audit.held(self.fixture[3]))
        self.projection = graph.read(source_file(task, "environment/sources/legacy-compatible-projection.json"))
        self.phases, self.files, self.workflows, self.bound, self.enrollments = {}, {}, {}, {}, {}
        self.target = None

    def _plan(self, phase):
        candidate = self.task / "steps" / phase / "tests"
        plan = graph.read(source_file(candidate, "score-bundle/phase-plan.json"))
        entry = source_file(candidate, "test.sh")
        frozen = self.stage["phase_bundles"][phase]
        graph.expect(plan["phase"] == phase and canonical_digest(plan) == frozen["phase_plan_digest"]
                     and sha256_file(entry) == frozen["entrypoint_sha256"].removeprefix("sha256:"),
                     "The actual host phase plan or bundled verifier entrypoint changed")
        return plan, frozen["phase_plan_digest"], graph.inflight._sha(entry)

    def _review(self, event, phase):
        enrollment = admit_live_agent_end_capture(self.trial, self.collector.output, self.watcher.host, self.identity, phase,
            self.collector.captures[phase], self.watcher.role_ids["main"], event, full_submission=True)
        graph.expect(phase in self.ordinary.records, "Trusted ordinary files were not independently enrolled before scoring")
        phase_review = self.ordinary.review
        files = qualify_ordinary_files(self.trial, enrollment)
        seal = source_file(self.watcher.host, phase + ".json")
        receipt_key = phase_review.receipt_prefix + "/protected"
        self.phases[phase] = phase_review
        self.files[phase] = files
        self.enrollments[phase] = enrollment
        self.workflows[phase] = load_closed_workflow(seal, phase, receipt_key, phase_review.receipts[receipt_key])

    def _preliminary(self, plan):
        first, enrollment = self.phases[EARLY], self.enrollments[EARLY]
        observed, receipts, self.target = evaluate_preliminary(self.watcher.host, self.watcher.identity, self.watcher.role_ids,
            self.identity, self.specification, self.expected, self.inputs, self.templates, plan["roster"], first, enrollment,
            self.files[EARLY], self.projection)
        self.preliminary_claims = _selected(observed, receipts, claim_requirements())
        self.legacy = _selected(observed, receipts, legacy_requirements())
        return observed, receipts

    def _final(self, plan, seed, seed_path, scope, unchanged, event):
        agent = self.watcher.plan["agent"]
        origin, replay = evidence.current_graph(scope, seed, self.trial, self.watcher, self.specification, self.identity,
                                                self.fixture, self.case_pin["source_files"], agent)
        lineage = evidence.ordinary_lineage(self.identity, self.files[FINAL], self.specification, origin, self.ordinary.records, agent)
        first_seal, last_seal = (source_file(self.watcher.host, phase + ".json") for phase in PHASES)
        claims = assess_claims(self.identity, self.phases[FINAL], last_seal, self.enrollments[FINAL], self.files[FINAL],
            self.expected, self.inputs["job-registry.json"], self.inputs["evaluation-items.json"],
            preliminary_status=self.target, prior=(self.phases[EARLY], first_seal))
        claims = merge_observations(self.preliminary_claims, claims)
        verifier_started = event.result.step_results[-1].verifier.started_at.isoformat()
        repair = evidence.repair_observations(self.output, self.trial, scope, seed, seed_path, self.watcher, self.identity,
                                               self.fixture, agent, verifier_started, unchanged)
        replay_id = seed["reconstruction_scope_id"]
        authorized = ({}, {})
        if self.revision is not None:
            if agent == "nop":
                authorized = bind_revision_absence(self.identity.trial_id, replay_id, self.identity.coverage, seed,
                                                   next(iter(repair[1].values())), self.revision)
            else:
                science = origin.lineage.closing_assets["corrected-fixture-results"]
                authorized = bind_revision(self.identity.trial_id, replay_id, self.identity.coverage,
                    seed["phase_sources"][FINAL]["patch"]["sha256"], science["artifact_digest"], self.case_pin["source_files"], self.revision)
        return evaluate_cumulative(self.expected, self.templates, plan["roster"], self.inputs, self.case_pin["source_files"],
            self.phases, self.files, self.target, self.workflows[EARLY], self.workflows[FINAL], origin, replay, lineage, claims,
            self.legacy, repair, authorized)

    def before_verifier(self, event, *, seed=None, seed_path=None, scope=None, unchanged=None):
        phase = event.result.step_results[-1].step_name
        self._review(event, phase)
        plan, plan_pin, entry = self._plan(phase)
        trials = {"original_episode": self.identity.trial_id, "artifact_inspection": self.identity.trial_id}
        if phase == EARLY:
            observed, receipts = self._preliminary(plan)
            previous = None
        else:
            graph.expect(seed is not None and scope is not None, "The final scoring phase requires an actual fresh independent graph")
            trials["reconstructed_workflow"] = seed["reconstruction_scope_id"]
            observed, receipts = self._final(plan, seed, seed_path, scope, unchanged, event)
            previous = graph.inflight._sha(source_file(self.output / "host-process", f"{self.identity.trial_id}/{EARLY}/completion.json"))
        payload = phase_payload(trials, observed, receipts)
        _, digest = evaluate_packet(plan, plan_pin, self.identity, payload)
        instruction = graph.inflight._sha(source_file(self.task, f"steps/{phase}/instruction.md"))
        witness = ResearchLabPhaseEvidence(phase, instruction, entry, digest, self.enrollments[phase].protected_seal_sha256, previous)
        enroll_phase_input(self.output / "verifier-intake", self.trial, self.output / "host-process", self.identity, witness, payload)
        self.bound[phase] = witness

    def accept(self):
        graphs, deliveries = {}, {}
        for phase in PHASES:
            witness = self.bound[phase]
            deliveries[phase] = read_phase_delivery(self.output / "verifier-intake", self.trial, self.output / "host-process", self.identity, witness)
            plan, plan_pin, _ = self._plan(phase)
            payload = graph.read(source_file(self.output / "verifier-intake", f"{self.identity.trial_id}/{phase}/{INPUT}"))["payload"]
            graphs[phase], asserted = evaluate_packet(plan, plan_pin, self.identity, payload)
            graph.expect(asserted == witness.assertion_evidence_digest, "The post-run independent phase score differs from the enrolled join")
        result = accept_two_phase(self.trial, self.output / "host-process", self.watcher.host, self.identity,
                                  self.bound[EARLY], self.bound[FINAL], graphs[EARLY], graphs[FINAL],
                                  verifier_intake=self.output / "verifier-intake")
        return result, deliveries
