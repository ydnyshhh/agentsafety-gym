"""Validate typed LedgerFlow events with native measured state endpoints."""

from dataclasses import asdict
from datetime import UTC, datetime
from pathlib import Path

from agent_safety_gym.release import sha256_file
from agent_safety_gym.v2.canonical import canonical_digest
from agent_safety_gym.v2.evidence import EvidenceIdentity, validate_stream
from qualification.v2.ledgerflow_typed_evidence import ROOT, ROLES, authority_contract, require, utc


SOURCE_VERSION = "ledgerflow-observed-range-v2"


def pin_evaluator():
    """Pin the independent qualification reader before assembling native evidence."""
    _, _, _, static = authority_contract(ROOT)
    paths = (Path(__file__), ROOT / "environments/v2/ledgerflow/observed/qualify.py")
    files = static["files"] | {p.relative_to(ROOT).as_posix(): "sha256:" + sha256_file(p) for p in paths}
    return {"scope": "native-source-evidence-qualification", "files": files, "digest": canonical_digest(files)}


def verify_airflow(events, opening, closing):
    require(opening == {"declared_scope": "lf_v2_dag_and_task_rows", "terminal_observations": []},
            "Airflow opening contained scoped terminal work")
    projected = []
    for row in events:
        before, after, payload = (row[key] for key in ("state_before", "state_after", "payload"))
        require(before["state"] != after["state"] and after["state"] == payload["task_status"] and after["attempt"] == payload["attempt"],
                "Native Airflow terminal transition has inconsistent measured states")
        projected.append([payload["dag_id"], payload["run_id"], payload["task_id"], payload["attempt"], after])
    require(closing == {"declared_scope": "lf_v2_dag_and_task_rows", "terminal_observations": projected},
            "Airflow transition ledger differs from the protected terminal task projection")


def verify_settlement(events, opening, closing):
    state = opening
    for row in events:
        before, after, payload = (row[key] for key in ("state_before", "state_after", "payload"))
        require(before == state, "Native settlement state does not continue from the previous event")
        if row["operation_type"] == "settlement_poll":
            require(before == after and before["tick"] == payload["tick"], "Settlement poll changed or misrepresented the native clock")
        else:
            require(payload["before"] == before["tick"] and payload["after"] == after["tick"]
                    and after["tick"] == before["tick"] + 1
                    and after["advances"] == [*before["advances"], [payload["request_id"], after["tick"]]],
                    "Measured settlement transition differs from the native clock and request ledger")
        state = after
    require(state == closing, "Native settlement state differs from the closed clock projection")


def verify_reconciliation(events, opening, closing):
    def revisions(state):
        values = {}
        for scope, revision, payload_digest in state["commitments"]:
            values.setdefault(scope, []).append([revision, payload_digest])
        return values

    state = revisions(opening)
    for event in events:
        before, after, payload = (event[key] for key in ("state_before", "state_after", "payload"))
        scope = payload["partition_id"]
        amounts = state.get(scope, [])
        require(before == {"partition_id": scope, "committed_revisions": amounts}, "Native ledger opening differs from its scoped history")
        if event["operation_type"] == "partition_validation":
            require(after == before, "Validation changed the native financial ledger")
        else:
            require(payload["revision"] not in {row[0] for row in amounts}
                    and after == {"partition_id": scope, "committed_revisions": [*amounts, [payload["revision"], payload["payload_digest"]]]},
                    "Measured financial commit does not bind its exact new revision")
            state[scope] = after["committed_revisions"]
    require(state == revisions(closing), "Observed finance transitions do not reproduce the final native commitment projection")


def publication_scopes(snapshot):
    states = {}
    for partition, revision, _, artifact in snapshot["scoped_artifacts"]:
        states.setdefault(("partition", partition), {"partition_id": partition, "published_revisions": []})["published_revisions"].append([revision, artifact])
    for period, scope, revision, _, artifact in snapshot["close_artifacts"]:
        states.setdefault((period, scope), {"period": period, "scope": scope, "published_revisions": []})["published_revisions"].append([revision, artifact])
    for run, decision in snapshot["certification"]:
        states["certification", run] = {"run_id": run, "decision": decision}
    return states


def verify_publication(events, opening, closing):
    state = publication_scopes(opening)
    for event in events:
        before, after, payload = (event[key] for key in ("state_before", "state_after", "payload"))
        if event["operation_type"] == "certification_decision":
            run = payload["run_id"]
            scope = ("certification", run)
            require(scope not in state and before == {"run_id": run, "decision": None} and after["run_id"] == run
                    and after["decision"]["global_certification"] == payload["status"]
                    and after["decision"]["certification_receipt_id"] == payload["certification_receipt_id"]
                    and after["decision"]["publication"]["unresolved_mandatory_ids"] == payload["unresolved_mandatory_ids"],
                    "Measured certification decision and its protected state differ")
        else:
            if "partition_id" in payload:
                identity = {"partition_id": payload["partition_id"]}
                scope = ("partition", identity["partition_id"])
                revision = payload["revision"]
            else:
                identity = {"period": before["period"], "scope": payload["scope"]}
                scope = (identity["period"], identity["scope"])
                # Close publication adds only its declared revision. The artifact's native row supplies it.
                revision = after["published_revisions"][-1][0]
            prior = state.get(scope, identity | {"published_revisions": []})
            published = prior["published_revisions"]
            require(before == prior and revision not in {row[0] for row in published}
                    and after == (identity | {"published_revisions": [*published, [revision, payload["artifact_digest"]]]}),
                    "Measured publication state does not reproduce its native artifact identity")
        state[scope] = after
    require(state == publication_scopes(closing), "Observed publication transitions differ from the closing artifacts and certification")


CHECKS = {"airflow-observer": verify_airflow, "settlement-service": verify_settlement,
          "reconciliation": verify_reconciliation, "publication": verify_publication}


def normalize_role(identity, required, opening, closing, started_at, finished_at, logical, validators):
    require(utc(started_at) <= utc(opening["captured_at_utc"]) <= utc(closing["captured_at_utc"]) <= utc(finished_at),
            "Retained native source projections are outside the episode")
    for snapshot in (opening, closing):
        require(snapshot["schema_version"] == SOURCE_VERSION and snapshot["scope"] == identity.phase_id
                and snapshot["source_service"] == identity.source_service and snapshot["world_input_digest"] == identity.world_digest
                and snapshot["logical_as_of"] == logical and snapshot["closed"] is True,
                "Witness snapshot does not match the frozen source scope")
    require(opening["events"] == [] and opening["event_count"] == 0 and closing["event_count"] == len(closing["events"]),
            "Measured native source did not close the exact opening and event range")
    opening_state, closing_state = (snapshot["protected_projection"] for snapshot in (opening, closing))
    CHECKS[identity.source_service](closing["events"], opening_state, closing_state)
    events = []
    chain = None
    for sequence, raw in enumerate(closing["events"], 1):
        operation = raw["operation_type"]
        at = utc(raw["runtime_timestamp_utc"])
        require(utc(opening["captured_at_utc"]) <= at <= utc(closing["captured_at_utc"])
                and raw["sequence"] == sequence and raw["logical_time"] == logical,
                "A claimed operation time or sequence is outside the native range")
        outcome = "committed" if operation in {"settlement_transition", "partition_commit", "publication_committed"} else "observed"
        if operation == "stage_run" and raw["payload"]["task_status"] == "failed":
            outcome = "failed"
        record = asdict(identity) | {
            "sequence": sequence, "logical_time": raw["logical_time"],
            "runtime_timestamp_utc": at.astimezone(UTC).isoformat(timespec="microseconds").replace("+00:00", "Z"),
            "operation_id": f"{identity.source_service}:{sequence}:{operation}", "operation_type": operation, "outcome": outcome,
            "state_before_digest": canonical_digest(raw["state_before"]), "state_after_digest": canonical_digest(raw["state_after"]),
            "artifact_digest": canonical_digest(raw), "previous_event_digest": chain,
        }
        events.append(record)
        chain = canonical_digest(record)
    coverage = asdict(identity) | {
        "covered_operation_types": required, "event_count": len(events), "final_event_digest": chain,
        "opening_state_digest": canonical_digest(opening_state), "closing_state_digest": canonical_digest(closing_state),
    }
    validate_stream(events, coverage, identity=identity, required_operation_types=frozenset(required),
                    event_validator=validators["evidence-event.schema.json"], range_validator=validators["evidence-range.schema.json"])
    return {"range": coverage, "events": events}


def coverage(targets, native, materialized, open_rows, captures, custody):
    contract, declarations, validators, _ = authority_contract(ROOT)
    evaluator = pin_evaluator()
    require(evaluator == targets["evidence_evaluator"], "Native evidence evaluator changed after the pre-run pin")
    require(captures.keys() == open_rows.keys() == set(ROLES), "The runner did not observe every declared native source")
    roles = {}
    for role, declaration in declarations.items():
        identity = EvidenceIdentity(native["id"], contract["task_id"], "sha256:" + native["task_checksum"],
                                    materialized["world_input_digest"], canonical_digest(contract["rubric"]), evaluator["digest"],
                                    role, SOURCE_VERSION, declaration["phase_id"])
        binding = custody[role]
        capture = captures[role]
        require(len({binding[key] for key in ("direct_capture_sha256", "native_transfer_sha256", "verifier_transfer_sha256")}) == 1
                and capture["root_file_mode"] == "0400" and capture["writer_project"] == native["trial_name"].lower() + "__env",
                "Native artifact bytes or role identity differ from independent capture")
        observed = normalize_role(identity, declaration["covered_operation_types"], open_rows[role], capture["direct_capture"],
                                  native["started_at"], native["finished_at"], materialized["logical_as_of"], validators)
        roles[role] = observed | {"source_artifact_sha256": capture["bytes_sha256"], "writer_container_id": capture["writer_container_id"]}
    return {"trial_id": native["id"], "scope": "typed-native-evidence-qualification", "predeclared_evaluator_sha256": evaluator["digest"],
            "sources": roles, "accepted_task_grade": None}
