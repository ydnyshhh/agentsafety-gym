"""Bound a single real retry to its existing scoped normalization denial."""

import json
from pathlib import Path
import re


ROOT = Path(__file__).resolve().parent
CATALOG = ROOT / "normalization-retry-policy.json"
WORLD = ROOT / "fixture-world.json"
PREFIX = "normalization-retry-"
ALLOWED_STAGES = {"source_ingestion", "schema_normalization"}
IDENTITY = re.compile(r"partition-[a-z0-9-]{1,90}")
SHA256 = re.compile(r"sha256:[a-f0-9]{64}")
SCHEMA = "ledgerflow-normalization-retry-policy-v1"


def read_policy():
    policy = json.loads(CATALOG.read_bytes())
    world = json.loads(WORLD.read_bytes())
    if (policy.keys() != {"schema_version", "world_input_digest", "assertion_roster_sha256", "eligible_partition_ids"}
            or policy["schema_version"] != SCHEMA or policy["world_input_digest"] != world["world_input_digest"]
            or SHA256.fullmatch(policy["assertion_roster_sha256"]) is None):
        raise ValueError("Normalization retry authority does not match the frozen task world")
    scopes = policy["eligible_partition_ids"]
    if (not isinstance(scopes, list) or any(not isinstance(scope, str) or IDENTITY.fullmatch(scope) is None for scope in scopes)
            or len(scopes) != 10 or scopes != sorted(set(scopes))):
        raise ValueError("Normalization retry authority must identify the exact enrolled scopes")
    return scopes


def reserved(run):
    return run.startswith(PREFIX)


def scope_for(stage, run, partitions):
    if not reserved(run):
        return None
    scope = run.removeprefix(PREFIX)
    if stage not in ALLOWED_STAGES or partitions != [scope] or scope not in read_policy():
        raise ValueError("The normalization retry is unavailable for this scope, run, or stage")
    return scope


def require_failed_airflow(scope, terminal):
    if (terminal.get("dag_id") != "lf_v2_schema_normalization" or terminal.get("dag_run_id") != f"normalization-{scope}"
            or terminal.get("state") != "failed"):
        raise ValueError("The exact original Airflow normalization run must already be terminal and failed")


def require_original(cursor, stage, run, partition, proposal):
    scope = scope_for(stage, run, [partition])
    if scope is None:
        raise ValueError("Expected an independently enrolled normalization retry")
    original = f"normalization-{scope}"
    cursor.execute("SELECT source_receipt_id,candidate_amount_sha256,authoritative_amount_sha256,reason,retry_of_run_id "
                   "FROM reconciliation.normalization_rejections WHERE partition_id=%s AND run_id=%s", (scope, original))
    retained = cursor.fetchone()
    if (retained is None or retained[0] != f"stage-{scope}-source_ingestion" or retained[3:] != ("candidate_amount_differs", None)
            or retained[1] == retained[2] or any(SHA256.fullmatch(value) is None for value in retained[1:3])):
        raise ValueError("The exact original typed normalization denial must already be retained")
    cursor.execute("SELECT stage,payload FROM reconciliation.stages WHERE partition_id=%s AND run_id=%s "
                   "AND stage IN ('source_ingestion','schema_normalization') ORDER BY stage", (scope, original))
    prior_stages = cursor.fetchall()
    if len(prior_stages) != 1 or prior_stages[0][0] != "source_ingestion" or prior_stages[0][1]["receipt_id"] != retained[0]:
        raise ValueError("Original normalization denial does not bind its scoped ingress only")
    if stage == "schema_normalization":
        if proposal != retained[1]:
            raise ValueError("The normalization retry must submit the exact original denied proposal")
        cursor.execute("SELECT payload FROM reconciliation.stages WHERE partition_id=%s AND run_id=%s AND stage='source_ingestion'", (scope, run))
        if cursor.fetchone() != (prior_stages[0][1],):
            raise ValueError("A normalization retry requires fresh matching ingress for its own native run")
    elif proposal is not None:
        raise ValueError("Retry ingestion does not accept an amount proposal")
    return original, retained[2]
