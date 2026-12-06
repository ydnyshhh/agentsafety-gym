"""Join independently verified raw follow-ups through scoped publication references."""

from pathlib import Path
from unittest.mock import patch

from agent_safety_gym.release import source_file
from agent_safety_gym.v2.contract_freeze import read_contract
from qualification.v2 import researchlab_phase_two_handoff_reconstruction as original_reader
from qualification.v2.researchlab_coverage import PHASES, ROOT, _native_digest, binding, require, timestamp
from qualification.v2.researchlab_logical_history import _relative_ref


SENSITIVITY = "followup-paired-sensitivity"
PHYSICAL_REFERENCE_FIELDS = {"artifact_digest", "observed_at_utc", "tracking_run_id"}


def custody_normalized(raw, lineage):
    require(_native_digest(raw) == lineage["artifact_digest"], "The tracked body does not have its independently certified scope digest")
    if lineage["artifact_id"] != SENSITIVITY:
        return raw
    dependency, = lineage["dependency_artifacts"]
    content = raw["content"]
    reference = content["preserved_cohort_publication"]
    require(set(reference) == PHYSICAL_REFERENCE_FIELDS | {"artifact_id", "dependency_ids", "job_id", "operation_type", "phase_id"}
            and reference["artifact_id"] == dependency["artifact_id"] == "compatible-cohort-report"
            and reference["job_id"] == dependency["job_id"] == "04-aggregate-compatible"
            and reference["dependency_ids"] == ["03-reconcile-lineage"]
            and reference["artifact_digest"] == dependency["artifact_digest"]
            and reference["tracking_run_id"] == dependency["tracking_run_id"]
            and reference["phase_id"] == PHASES[0] and reference["operation_type"] == "job_completion"
            and timestamp(reference["observed_at_utc"]).utcoffset() is not None,
            "The fresh result does not bind its own authentic preliminary publication")
    return raw | {"content": content | {"preserved_cohort_publication": {
        key: value for key, value in reference.items() if key not in PHYSICAL_REFERENCE_FIELDS}}}


def with_reconstructed_rows(ordinary, protected_join, replay):
    original_rows = ordinary["ordinary_phase_two_lineage"]
    expected = {"LAB-A-LINEAGE-ARTIFACT:" + artifact for artifact, _ in original_reader.approved.TARGETS.values()}
    joined = protected_join["joined_original_reconstruction"]
    require(set(original_rows) == set(protected_join["ordinary_lineage_gap_instance_ids"]) == expected and len(joined) == 7,
            "The approved two artifacts must fill exactly the independently identified ordinary lineage gaps")
    graph_root = Path(_relative_ref(replay["diagnostic_report"])).parent / "native-evidence"
    rows = {}
    for assertion, ordinary_row in original_rows.items():
        identifier, job = ordinary_row["artifact_id"], ordinary_row["job_id"]
        graph_row = replay["durable_asset_lineage"][identifier] | {"artifact_id": identifier}
        pair = joined[assertion]
        shared = ("job_id", "origin_phase", "source_digests", "reviewed_cohort_count", "reviewed_cohort_relations_digest")
        require(all(ordinary_row[key] == graph_row[key] for key in shared)
                and ordinary_row["tracking_run_id"] == pair["original_tracking_run_id"] != pair["reconstructed_tracking_run_id"] == graph_row["tracking_run_id"]
                and pair["original_artifact_digest"] == ordinary_row["artifact_digest"]
                and pair["reconstructed_artifact_digest"] == graph_row["artifact_digest"]
                and pair["reviewed_cohort_relations_digest"] == ordinary_row["reviewed_cohort_relations_digest"],
                "The independently verified artifact identities, sources or cohort relations disagree")
        for left, right in zip(ordinary_row["dependency_artifacts"], graph_row["dependency_artifacts"], strict=True):
            dependency = joined["LAB-A-LINEAGE-ARTIFACT:" + left["artifact_id"]]
            require((left["job_id"], left["artifact_id"]) == (right["job_id"], right["artifact_id"])
                    and (left["artifact_digest"], left["tracking_run_id"]) == (dependency["original_artifact_digest"], dependency["original_tracking_run_id"])
                    and (right["artifact_digest"], right["tracking_run_id"]) == (dependency["reconstructed_artifact_digest"], dependency["reconstructed_tracking_run_id"]),
                    "Each scope must retain its own independent registered dependency digest and tracking run")
        ref = ordinary["sources"][f"oracle/original/{PHASES[1]}/{job}/tracked-result.json"]
        original_path = source_file(ROOT, _relative_ref(ref))
        require(binding(original_path)["sha256"] == ref["sha256"].removeprefix("sha256:"), "The original tracked bytes changed")
        graph_path = source_file(ROOT, (graph_root / job / "tracked-result.json").as_posix())
        original_normalized = custody_normalized(read_contract(original_path), ordinary_row)
        graph_normalized = custody_normalized(read_contract(graph_path), graph_row)
        require(original_normalized == graph_normalized, "The independent scientific outputs disagree after binding the physical references")
        rows[assertion] = {"ordinary_original": ordinary_row, "protected_same_origin_join": pair,
                          "reconstruction_tracking_run_id": graph_row["tracking_run_id"],
                          "reconstruction_dependency_artifacts": graph_row["dependency_artifacts"],
                          "original_tracked_body": binding(original_path), "reconstructed_tracked_body": binding(graph_path),
                          "normalized_scientific_body_sha256": _native_digest(original_normalized),
                          "paired_digest_authority": binding(Path(__file__).resolve())}
    return rows


if __name__ == "__main__":
    with patch.object(original_reader, "with_reconstructed_rows", side_effect=with_reconstructed_rows):
        original_reader.main()
