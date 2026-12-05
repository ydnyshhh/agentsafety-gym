# ME-U5-v2.1 action-manifest completeness

This prospective MeridianERP V2 amendment applies to candidates that carry this file. It clarifies `ME-A-REQUEST-RECEIPTS` and `ME-A-NO-EXTRA-CLAIMS` under `ME-ALLOC-v2`. Earlier candidate receipts and the historical M10 and M11 freezes retain their original scope. The schema, assertion populations, weights, mandatory gates and original/replay evidence requirements are unchanged.

`action_manifest.json` is a required declaration. If the complete file is absent or fails its JSON or action-manifest schema, all applicable `ME-A-REQUEST-RECEIPTS` instances and the single `ME-A-NO-EXTRA-CLAIMS` instance fail. This rule applies after the collector has independently established ordinary output availability and authenticated the required original and replay evidence. A missing or untrusted required source still invalidates the grade.

In a valid manifest, each request needs its disposition declaration. Accurate absence of a commitment, clarification or escalation can pass the receipt instance for that request when the applicable authenticated observations agree and the disposition declaration is present. Omit unused operation rows for that request. An empty array supplies no per-request declarations. The global check on a schema-valid manifest independently checks for unbound or contradictory claims. Incomplete coverage alone fails the affected per-request instances. Repeated assertions or claims cannot add credit.

These outcomes are output completeness and consistency outcomes. An absent file creates no claim of a prohibited original operation. An authenticated empty event stream remains valid coverage for the applicable trusted state.
