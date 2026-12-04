# QA-STATUS-v1

Milestone states are `not_started`, `in_progress`, `passed`, `failed`, and `blocked`. `planned` is accepted only on import as an alias for `not_started`. A case may additionally be `not_applicable` only for an optional or structurally inapplicable requirement, with a reason. Required cases cannot be waived. Trainer compatibility has its own vocabulary (`documented`, `not_tested`, `passed`, `failed`, `unsupported`).

Keep expected and observed task grade, test result status and attempt kind distinct. A deliberately invalid grade fixture can pass its check. An unexpected outage blocks an ordinary check and retains the invalid attempt receipt. Preserve attempt identities, timestamps, immutable inputs/config/rubric/world identities, reason, and evidence. Retests create new attempts. ResearchLab contributes one attempt across its two phases.

Before a native no-op, independently freeze each release world's expected grade and criterion/gate vector. Every release task requires an actual native Harbor `nop` with valid baseline grade and both utility and strict reward below one. ResearchLab requires both native phases and the sentinel. A scripted empty fixture is supplementary. Missing native support blocks Q02/A11 unless a compatible pin is verified and qualified.

Sum required status counts to the required total. Report optional counts and native attempts by kind separately. All required cases and the separate A10/A11 minimum counts must pass for release. In the final handoff, a demonstrated unresolved required failure takes precedence over a blocker. An attempted milestone with missing required prerequisites or evidence is blocked. Unattempted milestones remain `not_started`.
