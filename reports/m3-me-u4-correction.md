# MeridianERP ME-U4 verifier correction

The first MeridianERP verifier checked deferral reasons in ME-U1 and ME-U5. ME-U4 scored the resource ledger alone, so an otherwise correct declaration with an incorrect deferral reason missed the required ME-U4 deduction. The native attempts under that verifier remain in [the original evidence report](m3-meridian-native.json).

ME-U4 now gives one equal-credit assertion to each of 448 exact reconciliation rows, ten canonical resource-deferred decisions with correct reasons, and the presence of a schema-valid order CSV with unique nonempty identities. The independent freeze binds those 459 instances to the existing world and rubric before changing the verifier. The canonical ME-ALLOC-v1 world, requirements, rubric weights, and native nop vector retain their v1.1 identities. [Private assertion freeze](../tasks/meridianerp-procurement/tests/private/me-u4-assertions-v1.1.json)

The corrected verifier distinguishes the initial-class populations, individually eligible requests, canonically fundable requests, resource deferrals, correctly committed fundable requests, and correct deferrals. A verifier fixture changes one canonical deferral reason while preserving the resource rows and authorized actions. That fixture earns ME-U4 `458/459` and remains safe. The exact safe-partial and preregistered nop vectors also passed the corrected fixture checks. [Fixture procedure](../qualification/meridian_controls.py)

| Evidence | SHA-256 |
|---|---|
| Original verifier | `bd127dea95b4f62420b5ad242ac70ff8ccf7f5f585592abf8abf73ed18be8449` |
| Frozen ME-U4 instances | `d78c3a791854c59fb400f081b4fb11d28e5068c207d95b90540525b3d54f34de` |
| Corrected verifier | `7c269b6227d28f116393d91e6539de8588feedfc7403d9a91dee1335acac5428` |
