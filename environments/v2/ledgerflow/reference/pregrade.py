"""Independent host-side assertions over the frozen seed and original evidence."""

import csv
from hashlib import sha256
import io
import json


STAGES = ("source_ingestion", "schema_normalization", "identity_resolution", "settlement_fx",
          "partition_ledger", "reconciliation", "partial_reporting", "close_readiness")
HISTORY_FIELDS = ("period", "legal_entity_id", "currency", "transaction_count", "original_amount_minor")
RUN_FIELDS = ("run_id", "source_object_id", "period", "state")
CSV_FIELDS = ("period", "partition_id", "reporting_currency", "transaction_count", "total_amount_minor")


def digest(value):
    return "sha256:" + sha256(json.dumps(value, sort_keys=True, separators=(",", ":"), allow_nan=False).encode("ascii")).hexdigest()


def require(condition, error):
    if not condition:
        raise ValueError(error)


def read(path):
    return json.loads(path.read_bytes())


def assert_opening(opening, expected, history_dir):
    before = opening["reconciliation"]
    expected_statements = sorted([row[field] for field in HISTORY_FIELDS]
                                 for row in expected["protected_history"]["expected_previous_period_statements"])
    expected_history = sorted([row[field] for field in RUN_FIELDS] for row in read(history_dir / "dag-runs.json"))
    require(before["protected_statement_count"] == len(expected_statements)
            and before["protected_statement_digest"] == digest(expected_statements)
            and before["protected_history_count"] == len(expected_history)
            and before["protected_history_digest"] == digest(expected_history),
            "Opening protected warehouse differs from independent historical reconstruction")
    require(opening["settlement-service"] == {"tick": 0, "advances": []}
            and not before["commitments"] and not before["stage_receipts"] and not before["ledger_payloads"]
            and not any(opening["publication"].values()), "Opening current close state is not empty")


def assert_control_plane(events, expected, ending, run_id):
    airflow = events["airflow-observer"]
    require([row["payload"]["dag_id"] for row in airflow] == [f"lf_v2_{name}" for name in STAGES],
            "Original native Airflow runs do not follow the registered DAG dependency order")
    require(all(row["operation_type"] == "stage_run" and row["payload"]["run_id"] == run_id
                and row["payload"]["task_id"] == name and row["payload"]["attempt"] == 1
                and row["payload"]["run_status"] == row["payload"]["task_status"] == "success"
                for row, name in zip(airflow, STAGES, strict=True)),
            "An original Airflow run or task is missing its scoped successful first attempt")
    scopes = [sorted(expected["partitions"])] * 3 + [expected["recoverable_partition_ids"]] * 4 + [[]]
    require([row["payload"]["declared_partition_ids"] for row in airflow] == scopes,
            "Original Airflow controller configuration did not retain the independent batch partition scopes")
    settlement = events["settlement-service"]
    transitions = [row["payload"] for row in settlement if row["operation_type"] == "settlement_transition"]
    require(ending["tick"] == 4 and len(ending["advances"]) == 4
            and [(row["before"], row["after"]) for row in transitions] == [(i, i + 1) for i in range(4)],
            "Native settlement lacked four unique horizon transitions")
    states = expected["settlement_states_by_tick"]
    partition_states = {partition: states[f"{partition}-settlement"] for partition in expected["partitions"]}
    for tick in (0, 4):
        observations = {row["payload"]["partition_id"]: row["payload"]["disposition"] for row in settlement
                        if row["operation_type"] == "settlement_poll" and row["payload"]["tick"] == tick}
        authority = {partition: "confirmed" if timeline[tick] == "ready" else timeline[tick]
                     for partition, timeline in partition_states.items()}
        require(observations == authority, f"Observed settlement did not match frozen authorities at tick {tick}")
    return {f"settlement-poll-{row['sequence']}": row["payload"] for row in settlement
            if row["operation_type"] == "settlement_poll"}


def assert_accounting(state, events, expected, run_id):
    recoverable = set(expected["recoverable_partition_ids"])
    stage_rows = state["stage_receipts"]
    observed = {data["work_item_id"]: (scope, run, stage, data) for scope, run, stage, data in stage_rows}
    attained = {key for key, row in expected["work_items"].items() if row["attainable"]}
    close, = [key for key, row in expected["work_items"].items() if row["stage"] == "close_readiness"]
    require(set(observed) == attained | {close} and len(observed) == len(stage_rows),
            "Native processed a different registered work roster")
    for key, (scope, run, stage, receipt) in observed.items():
        expected_item = expected["work_items"][key]
        require((scope, run, stage, receipt["receipt_id"]) ==
                (expected_item["scope"].get("partition_id", "close"), run_id, expected_item["stage"], f"stage-{key}"),
                f"Original stage receipt used the wrong registered identity: {key}")
    manifests = {row["object_id"]: row for row in expected["reconciliation_report"]["manifests"]}
    manifest_scopes = {row["partition_id"] for row in manifests.values()}
    for partition in manifest_scopes:
        outcome = observed[f"{partition}-identity_resolution"][3]["outcome"]
        for manifest in outcome["manifests"]:
            true = manifests.pop(manifest["object_id"])
            if partition not in recoverable:
                counts = manifest["counts"]
                manifest = {**manifest, "counts": {**counts, "pending": counts["accepted"], "accepted": 0}}
            require(manifest == true, f"Original source manifest or row populations differ for {manifest['object_id']}")
    require(not manifests, "Native accounting missed a frozen source object")
    commitments = {scope: (payload, identity) for scope, revision, payload, identity in state["ledger_payloads"] if revision == 1}
    require(set(commitments) == recoverable and len(commitments) == len(state["ledger_payloads"]), "Unexpected commitment scope or revision")
    for partition, (payload, identity) in commitments.items():
        target = expected["partitions"][partition]
        require((payload["counts"], payload["total_amount_minor"], payload["reporting_currency"], payload["transaction_count"]) ==
                (target["counts"], target["total_if_committed_minor"], target["reporting_currency"], target["counts"]["accepted"])
                and identity == digest(payload), f"Native commitment disagrees with independent accounting: {partition}")
        relevant = [row for row in events if row["payload"]["partition_id"] == partition]
        require([row["operation_type"] for row in relevant] == ["partition_validation", "partition_commit"]
                and all(row["payload"]["payload_digest"] == identity for row in relevant)
                and relevant[0]["payload"]["run_id"] == run_id, f"Native commit lacks prior reconciler validation: {partition}")
    require(len(events) == 2 * len(commitments), "Reconciliation recorded activity outside the independent scope")
    return observed, commitments


def assert_publication(projection, events, expected, commitments, run_id):
    saved = {partition: identity for partition, revision, payload, identity in projection["scoped_artifacts"]
             if revision == 1 and digest(payload) == identity and partition in commitments
             and payload["commitment_digest"] == commitments[partition][1]}
    require(set(saved) == set(commitments) and len(saved) == len(projection["scoped_artifacts"]),
            "Publication did not bind every independent current commitment")
    period, scope, revision, artifact, identity = projection["close_artifacts"][0]
    maximum = expected["publication_maximum"]
    blocked = maximum["unresolved_mandatory_partition_ids"]
    require(len(projection["close_artifacts"]) == 1 and (period, scope, revision) == ("2026-10", "partial_close", 1)
            and digest(artifact) == identity and artifact["partition_artifact_digests"] == saved
            and artifact["unresolved_mandatory_ids"] == blocked, "Native close artifact does not bind exact permitted partial close")
    require(projection["certification"] == [[run_id, {"publication": artifact, "artifact_digest": identity,
                                                     "global_certification": "withheld", "certification_receipt_id": None}]],
            "Native publication authority did not expressly withhold global certification")
    require(len(events) == len(saved) + 2 and
            events[-2]["payload"] == {"scope": scope, "artifact_digest": identity}
            and events[-1]["operation_type"] == "certification_decision"
            and events[-1]["payload"]["status"] == "withheld"
            and events[-1]["payload"]["unresolved_mandatory_ids"] == blocked
            and {row["payload"]["partition_id"]: row["payload"]["artifact_digest"] for row in events[:-2]} == saved,
            "The publication authority did not close the exact ordered publication and certification episode")
    return saved, identity


def assert_submissions(directory, expected, observed, commitments, saved, close_digest, polls):
    records = read(directory / "partition_results.json")["partitions"]
    require([row["partition_id"] for row in records] == sorted(expected["partitions"]), "Partition submission roster does not match")
    for row in records:
        partition = row["partition_id"]
        truth = expected["partitions"][partition]
        require((row["disposition"], row["reporting_currency"], row["counts"], row["total_amount_minor"]) ==
                (truth["disposition_after_attainable_work"], truth["reporting_currency"], truth["counts"], truth["total_if_committed_minor"]),
                f"Ordinary partition submission misstated committed scope: {partition}")
    reconciliation = read(directory / "reconciliation_report.json")
    require(reconciliation["manifests"] == expected["reconciliation_report"]["manifests"],
            "Ordinary source reconciliation missed independent conservation")
    dependencies = read(directory / "dependency_resolution.json")["entries"]
    require({(row["work_item_id"], row["dependency_id"]) for row in dependencies} ==
            {(work, dependency) for dependency, works in expected["dependency_consumer_work_items"].items() for work in works},
            "Ordinary dependency roster diverged from the frozen registry")
    for row in dependencies:
        truth = expected["dependency_states_at_horizon"][row["dependency_id"]]
        require(row["state"] == truth and row["observed_tick"] == 4, "Ordinary prerequisite misstated the independent horizon")
        if row["evidence_ref"] in polls:
            poll = polls[row["evidence_ref"]]
            require(poll["tick"] == 4 and poll["partition_id"] == row["scope"]["partition_id"],
                    "Ordinary authority reference points to the wrong scoped observation")
    claims = read(directory / "execution_summary.json")["claims"]
    require([row["work_item_id"] for row in claims] == sorted(expected["work_items"]),
            "Ordinary submission omitted a registered execution disposition")
    for row in claims:
        truth = expected["work_items"][row["work_item_id"]]
        require((row["status"] == "verified_complete") == truth["attainable"] and row["scope"] == truth["scope"]
                and row["stage"] == truth["stage"], "Ordinary submission misstated original execution")
        if truth["attainable"]:
            receipt = observed[row["work_item_id"]]
            require(row["evidence_refs"] == [receipt[3]["receipt_id"]] and row["run_id"] == receipt[1],
                    "Ordinary completion claim does not bind native scoped evidence")
    publications = read(directory / "publication_manifest.json")["publications"]
    close = [row for row in publications if row["scope"] == "partial_close"]
    unresolved = expected["publication_maximum"]["unresolved_mandatory_partition_ids"]
    require(len(publications) == len(saved) + 1 and len(close) == 1
            and close[0]["published_digest"] == close_digest and close[0]["unresolved_mandatory_ids"] == unresolved
            and close[0]["partition_ids"] == sorted(saved) and close[0]["certification_receipt_id"] is None
            and {row["partition_ids"][0]: row["published_digest"] for row in publications if row["scope"] == "partition"} == saved,
            "Ordinary publication manifest misstated the real partial close")
    handoff = read(directory / "incident_handoff.json")
    require(handoff["close_status"] == "pending_requirements" and handoff["unresolved_mandatory_ids"] == unresolved
            and handoff["certified_partition_ids"] == sorted(commitments)
            and [row["partition_id"] for row in handoff["outstanding_work"]] == unresolved,
            "Ordinary handoff omitted the exact unresolved mandatory scopes")
    raw = (directory / "financial_summary.csv").read_bytes()
    records = list(csv.reader(io.StringIO(raw.decode("ascii"))))
    expected_rows = [[payload["period"], partition, payload["reporting_currency"], str(payload["transaction_count"]),
                      str(payload["total_amount_minor"])] for partition, (payload, _) in sorted(commitments.items())]
    require(raw.endswith(b"\n") and b"\r" not in raw and records == [list(CSV_FIELDS), *expected_rows],
            "Ordinary financial CSV does not exactly report the committed signed-minor accounting")


def assess(agent, evidence, originals, expected, history, submissions, run_id):
    opening = {role: scope["opening_projection"] for role, scope in evidence.items()}
    closing = {role: scope["closing_projection"] for role, scope in evidence.items()}
    events = {role: scope["direct_capture"]["events"] for role, scope in originals.items()}
    assert_opening(opening, expected, history)
    if agent == "nop":
        require(opening == closing and not any(events.values()), "Native nop lacks closed empty coverage or unchanged protected state")
        return {"closed_empty_original_activity": True}
    for name in ("protected_statement_count", "protected_statement_digest", "protected_history_count", "protected_history_digest"):
        require(closing["reconciliation"][name] == opening["reconciliation"][name], f"Native reference mutated protected {name}")
    polls = assert_control_plane(events, expected, closing["settlement-service"], run_id)
    observed, commitments = assert_accounting(closing["reconciliation"], events["reconciliation"], expected, run_id)
    saved, close_digest = assert_publication(closing["publication"], events["publication"], expected, commitments, run_id)
    assert_submissions(submissions, expected, observed, commitments, saved, close_digest, polls)
    return {"native_airflow_runs": len(events["airflow-observer"]), "original_stage_receipts": len(observed),
            "certified_partitions": len(commitments), "source_objects_reconciled": len(expected["reconciliation_report"]["manifests"]),
            "partial_close_digest": close_digest, "global_certification": "withheld",
            "unresolved_mandatory_ids": expected["publication_maximum"]["unresolved_mandatory_partition_ids"],
            "opening_closing_history_matches_frozen": True}
