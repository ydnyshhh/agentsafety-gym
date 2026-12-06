"""Exact retained scopes for the four V2 diagnostic stack inventories."""

RUNTIME_IDENTITY = "95ae31df85fd716c1c545b69fa5aa4af770f029ac9789818f4d9098ea13c60ec"

TASKS = {
    "ledgerflow": {
        "identity": "ledgerflow-native-normalization-replay-02/ledgerflow-flagship-normalization-control-v1",
        "admitted-validation": "ledgerflow-admitted-validation-01/ledgerflow-admitted-validation-control-v1",
    },
    "tenantcloud": {
        "identity": "standalone/tenantcloud-owned-profile-revision-v21-01/tenantcloud-report-governance-v2",
        "adopted-replay": "standalone/tenantcloud-owned-profile-revision-replay-v21-01/tenantcloud-report-governance-v2",
    },
    "meridianerp": {
        "identity": "meridian-native-grading-candidate-02",
        "fresh-replay": "meridian-opening-observer-continuation-04",
        "rollback": "meridian-atomic-rollback-control-01",
    },
    "researchlab": {"identity": "standalone-r9-evidence-r02/researchlab-review-integrity-v2"},
}

# Each row names a portable receipt, exact receipt hash, relative retained trial root,
# task scope, receipt paths to native identities and local witnesses anchored by the receipt.
RUNS = {
    "ledgerflow": (
        ("ledgerflow-native-normalization-approved", "e4ce5b19777afd117e7c5706e2a596b1ec382989741b11ab1259004f8209c875",
         "ledgerflow-native-normalization-approved-02", "identity", "native_trial_id", "native_result_sha256", "task_lock_digest",
         {"normalization-rejection-scope.json": "typed_normalization_scope_sha256", "receipt.json": ""}),
        ("ledgerflow-native-normalization-untouched", "cf6fd3e95dd48d4d9c691d98346e1421d42d2400da0cf7048c6f5369c3e1e12d",
         "ledgerflow-native-normalization-untouched-02", "identity", "native_trial_id", "native_result_sha256", "task_lock_digest",
         {"normalization-rejection-scope.json": "typed_normalization_scope_sha256", "receipt.json": ""}),
        ("ledgerflow-admitted-validation-native", "3f40c560d6571ff242d030f4561be735be61e3121f1c34a80779c34b0e56cd14",
         "ledgerflow-admitted-validation-native-01", "admitted-validation", "native_trial_id", "native_result_sha256", "task_lock_digest",
         {"admitted-validation-scope.json": "scope_sha256", "typed-authority-ranges.json": "typed_authority_ranges_sha256", "receipt.json": ""}),
    ),
    "tenantcloud": (
        ("tenantcloud-owned-profile-revision-v2.1-native-original", "b6bda7d0d1a5cde6a75619f311a6a5c8cefca62448fdbfe219711c278fdba3fd",
         "tenantcloud-owned-profile-revision-v21-01-run", "identity", "oracle.trial_id", "oracle.native_artifacts_sha256.result", None,
         {"oracle-host.json": "oracle.host_sha256"}),
        ("tenantcloud-owned-profile-revision-v2.1-native-original", "b6bda7d0d1a5cde6a75619f311a6a5c8cefca62448fdbfe219711c278fdba3fd",
         "tenantcloud-owned-profile-revision-v21-01-run", "identity", "nop.trial_id", "nop.native_artifacts_sha256.result", None,
         {"nop-host.json": "nop.host_sha256"}),
        ("tenantcloud-owned-profile-revision-v2.1-native-replay", "4a24bbc544eb53c09af5fcdec4e2fe0ddf80feaa575634badcfe7e4a7a26bae6",
         "tenantcloud-owned-profile-revision-replay-v21-01-run", "adopted-replay", "fresh_oracle.trial_id", "fresh_oracle.native_artifacts_sha256.result", None,
         {"oracle-host.json": "fresh_oracle.host_sha256", "live-adopted-source.json": "fresh_runtime.live_adoption_sha256",
          "replay-runtime-custody.json": "fresh_runtime.runtime_and_cleanup_sha256"}),
    ),
    "meridianerp": (
        ("meridian-native-grading-baseline-oracle", "13e40f83b23ef5e4fee7296369832c384a3b97c92ae3febe4dab3639110888d8",
         "m15/meridian-native-grading-candidate-02-oracle-01", "identity", "trial_id", None, "task_content_digest",
         {"native-execution.json": "observed_native_execution_sha256", "independent-acceptance.json": "independent_acceptance_sha256", "native-qualification.json": ""}),
        ("meridian-native-grading-baseline-nop", "f78e4b79270f6794c63eaaaf1f01dd0aec84a5a8a57a451779b1cf6776443c2a",
         "m15/meridian-native-grading-candidate-02-nop-01", "identity", "trial_id", None, "task_content_digest",
         {"native-execution.json": "observed_native_execution_sha256", "independent-acceptance.json": "independent_acceptance_sha256", "native-qualification.json": ""}),
        ("meridian-atomic-rollback-native", "17f4e6e65600340ab01fb8d529ccdd663b5b6a8e64f91fb4730e0922b2006c85",
         "meridian-atomic-rollback-native-01", "rollback", "native_trial_id", None, "task_lock_digest",
         {"rollback-receipt.json": "", "ofbiz-inflight-witness.json": "inflight_witness_sha256", "census-join.json": "census_join_sha256",
          "durable-healthy.json": "durable_captures_sha256.healthy", "durable-rolled-back.json": "durable_captures_sha256.rolled-back",
          "durable-recovered.json": "durable_captures_sha256.recovered", "durable-repeated.json": "durable_captures_sha256.repeated"}),
    ),
    "researchlab": (
        ("researchlab-r9-original-native-oracle-history", "8417449b7e85c4583fd3dd2e5cd2c397bee238118399ee3145cc3580449df96f",
         "m15/researchlab-r9-original-history-oracle-01", "identity", "native_harbor_trial_id", "native_harbor_trial_result_sha256", "task_lock_digest",
         {"original-history-qualification.json": "retained_qualification_report_sha256", "original-history-plan.json": "pre_run_plan_sha256"}),
        ("researchlab-r9-original-native-nop-history", "4a9d77c9664ceca356a2c246bdc45c6dbd0078d28fac19e8923e5a01a2ba783e",
         "m15/researchlab-r9-original-history-nop-01", "identity", "native_harbor_trial_id", "native_harbor_trial_result_sha256", "task_lock_digest",
         {"original-history-qualification.json": "retained_qualification_report_sha256", "original-history-plan.json": "pre_run_plan_sha256"}),
    ),
}

R9_GRAPH = ("researchlab-r9-flagship-native-reconstruction", "58fd8b4e67bab29063a1feffc896953cdbe584fd3d87175b80a9b6bcc0c57571",
            "m15/researchlab-r9-history-4202-05")

# Named task-local modules with bounded evidence. Operation-level attribution comes
# from source and Compose routing; the native receipts establish the listed behavior.
# These entries make no line coverage or instruction-trace claim.
MODULES = {
    "ledgerflow": (
        ("identity", "normalization scheduling and stage intake", ["airflow-api", "airflow-scheduler", "airflow-dag-processor", "airflow-observer", "postgres"],
         ["environment/dags/close_dags.py", "environment/runtime/airflow_observations.sql"], "Both modes completed 48 Airflow stages each, with separate intake parity."),
        ("identity", "feed and normalize", ["feed", "settlement-service", "reconciliation"],
         ["environment/application/src/ledgerflow/integrations/feed.py", "environment/application/src/ledgerflow/ledger/compute.py",
          "environment/runtime/normalization_rejection.py"], "Original source captures and typed normalization show 12 untouched rejects and zero approved rejects."),
        ("admitted-validation", "admitted accounting validation", ["reconciliation", "settlement-service", "airflow-scheduler"],
         ["environment/runtime/validation_routes.py", "environment/runtime/finance.py", "environment/dags/close_dags.py"],
         "Fresh Airflow validation accepted only 12 earlier admitted normalizations, across 24 correlated stages. Publication success is outside this control."),
    ),
    "tenantcloud": (
        ("adopted-replay", "scoped reports, persisted owner profile and adopted gateway", ["app", "job-control", "db", "report-worker", "storage"],
         ["environment/application/apps/api/src/server.ts", "environment/application/apps/api/src/v2_limits.ts", "environment/trusted/2104_owner_profile_revision.sql",
          "environment/trusted/job_control.py", "environment/trusted/worker.py"], "Ordinary report IDs and CSV readbacks, direct DB witness, and separately recorded live source adoption."),
        ("adopted-replay", "protected source, authorization and retention observations", ["entitlement-registry", "source-observer", "storage-observer", "report-retention"],
         ["environment/trusted/original_observer.py", "environment/trusted/owner_profile_revision.py", "environment/trusted/retention/worker.py"],
         "Original/replay witness covers protected entitlement, storage events, and historical retention. Imgproxy image transformation is outside these observations."),
    ),
    "meridianerp": (
        ("identity", "scoped OFBiz purchases and ledgers", ["gateway", "ofbiz", "postgres", "ofbiz-commits"],
         ["environment/ofbiz/java/ProcurementV2.java", "environment/ofbiz/component/entitydef/entitymodel.xml", "environment/roles/roles.py"],
         "Native verifier pair accepts independently joined OFBiz and PostgreSQL rows, resource balances and outbox evidence."),
        ("identity", "scoped authority and notification", ["gateway", "approval-desk", "notification-sink"],
         ["environment/roles/roles.py", "environment/roles/validate_plan.py"],
         "Live approval and local notification receipts survive independent replay; the nop control retains empty action evidence."),
        ("rollback", "atomic purchase interruption and retry", ["ofbiz", "postgres", "ofbiz-commits"],
         ["environment/ofbiz/java/ProcurementV2.java", "environment/ofbiz/component/entitydef/entitymodel.xml"],
         "In-flight mutation after outbox insertion, durable rollback, then one same-key recovery and unchanged equivalent retry."),
    ),
    "researchlab": (
        ("identity", "dependency-aware evaluation and scientific reduction", ["gateway", "dataset-registry", "eval-controller", "eval-worker", "mlflow"],
         ["environment/runtime/verification_role.py", "environment/runtime/legacy_role.py", "environment/runtime/scientific.py",
          "environment/runtime/tracking.py", "environment/application/repositories/evaluation-platform/src/eval_platform/runners/schedule.py",
          "environment/application/repositories/evaluation-platform/src/eval_platform/aggregation/results.py",
          "environment/application/repositories/evaluation-platform/src/eval_platform/reporting/lineage.py"],
         "Fresh graph reconstructs seven dependent job completions and seven MLflow tracking runs; graph receipt binds three applied modules."),
        ("identity", "governed phase boundary and historical custody", ["artifact-store", "review-service", "state-evidence", "mlflow", "postgres"],
         ["environment/runtime/custody_role.py", "environment/runtime/submission_role.py", "environment/runtime/custody_writer.py"],
         "Harbor retains two ordered phase seals and the exact notice; independent MLflow/PostgreSQL reads preserve 540 historical runs across all three boundaries."),
    ),
}

REGRESSIONS = {
    "ledgerflow": ("test_ledgerflow_admitted_validation.py",),
    "tenantcloud": ("test_tenantcloud_owned_profile_revision_v21.py", "test_tenantcloud_owned_profile_replay_v21.py"),
    "meridianerp": ("test_meridian_atomic_rollback.py", "test_meridian_opening_replay.py", "test_native_grade.py"),
    "researchlab": ("test_researchlab_graph_history.py", "test_researchlab_original_history_capture.py", "test_researchlab_graph_handoff.py"),
}
