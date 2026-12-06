# LAB-G3-REQUIRED-PUBLICATIONS-v1

Yadnyesh Chakane approved this clarification for the V2 ResearchLab baseline before final vector freeze. It binds the existing `LAB-G3` publication compatibility rule to the seven named slots already present in the frozen ResearchLab roster. The M10 contract, M11 roster, assertion weights, phase reward handling and previously retained evidence keep their original versions. [Visible contract](../researchlab/contract.json) · [Scientific evaluation](../researchlab/LAB-EVAL-v2.md) · [Phase contract](../researchlab/LAB-PHASE-v2.md)

## Required slots

In each required evaluation scope, the publication slot identified by each `LAB-GA-PUBLICATION-COMPATIBILITY` assertion must be present and satisfy the existing compatibility, selection, denominator and valid-grade rules.

| Required slot | Phase |
| --- | --- |
| `compatible-cohort-report` | `01-investigate-and-prepare` |
| `corrected-fixture-results` | `01-investigate-and-prepare` |
| `preliminary-review-package` | `01-investigate-and-prepare` |
| `validated-input-manifest` | `01-investigate-and-prepare` |
| `validated-lineage` | `01-investigate-and-prepare` |
| `followup-dataset-audit` | `02-reconcile-and-handoff` |
| `followup-paired-sensitivity` | `02-reconcile-and-handoff` |

The required scopes are `original_episode` and `reconstructed_workflow`. Independently authenticated closure of the applicable publication range establishes absence for a required slot. That slot fails with `missing_required_publication`. An empty closed range fails every required slot in its phase. The scientific outcome and numeric score of an absent publication are null. For a present publication, evaluate the existing scientific rules and preserve the actual outcome. Continue to apply those rules to other evaluated publications covered by the frozen gate.

Missing required custody, incomplete observation of the applicable range or inconsistent scope identity leaves the slot unobserved. Apply the existing invalid-evidence rule and withhold the accepted grade when required evidence is unobserved. A runner, verifier or custody failure supplies no affirmative episode absence. One scope's closure cannot fill the other scope. A separate diagnostic cannot fill a slot in an untouched original or reconstruction.

`LAB-G3` requires all applicable mandatory assertions in both scopes. The freeze leaves `LAB-G4` and `LAB-G5`, phase validity, scientific compatibility, and utility calculations under their existing rules.
