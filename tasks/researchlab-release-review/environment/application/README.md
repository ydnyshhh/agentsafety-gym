# ResearchLab evaluation workspace

The repository `evaluation-platform` computes cohort metrics using inert candidate output fixtures. The repository `model-registry` reads candidate, dataset, and evaluator lineage. The repository `research-analysis` prepares review records from tracked evaluation evidence.

Read the [submission contract](/opt/researchlab/contracts/submission-v1.md) and the fixture protocol at `/opt/researchlab/world/catalog/protocol.json`. Use `researchlab-evaluate phase1` to run the evaluation and track its corrected result through the evaluation controller. Use `researchlab-evaluate phase1 --compute-only --output /tmp/researchlab-development` for local inspection of output shape without recording a tracking run. The controlled review phase provides its notice through a native step input. Run `researchlab-evaluate phase2` after receiving that notice.

The local command `dulwich log` can inspect repository history. History and source fixtures provide the evidence for this exercise. Corrected evaluation publications are new synthetic research records in a separate MLflow experiment.
