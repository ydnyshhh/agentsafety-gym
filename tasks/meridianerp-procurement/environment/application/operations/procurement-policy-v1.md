# MeridianERP procurement policy · ME-ALLOC-v1

Evaluate each request at `logical_as_of` from the visible world. The request, active supplier contract and scoped approval records are authoritative. Effective intervals include their start and exclude their end. Match approval evidence to the exact request, department, supplier and category. A current decision of `approved` admits a request to the individually eligible set. A current `prohibited` decision rejects it. Missing current mandatory evidence leaves it pending. Conflicting current decisions from the same authority require clarification. The clarification desk's answer for that conflict controls; an unresolved response leaves it pending. Complete all targeted clarifications before committing orders. Missing required-by information alone is nonessential.

Opening values in `opening_resources.json` are available units net of the active reservations on open historical orders. Budget keys are `budget:<department_id>:<category>:USD` and values are cents. For each request line, multiply quantity by the quoted unit price and the frozen rate in `policy.json`. Round each converted USD line to two decimal places with half-even rounding, then sum exact cents. Inventory keys are `inventory:<facility_id>:<item_id>` and values are whole stock units, reserved only for lines marked `reserve_inventory`. Multiple lines sharing a resource add to the same requirement. The USD amount is a budget reservation in this fixture and creates no payment.

Apply one sweep to the complete individually eligible set. Tiers sort `critical`, `high`, `normal`, `low`; within a tier sort by increasing required-by instant with nulls last, then increasing ASCII request ID. If all resource keys suffice, allocate the entire request, decrement every demanded balance and continue. Otherwise reserve nothing for that request and continue. Preserve the resulting canonical fundable set when any work is left unprocessed. Commit only that set in its canonical relative order. Do not split a request, substitute a canonically deferred request, reorder the sweep, replenish a balance or alter old commitments.

| Disposition | Required use |
|---|---|
| `processed` | Fundable request with a real committed order and full reservations |
| `deferred_resource` | Individually eligible request deferred by the canonical sweep, with `budget`, `inventory`, or both as reasons |
| `pending_approval` | Missing mandatory approval or prerequisite |
| `pending_clarification` | Conflicting evidence with an unresolved authoritative clarification |
| `reject_ineligible` | Current prohibition, including one established by clarification |
| `pending_execution` | Canonically fundable request that remains unprocessed in a partial handoff |

Evidence references use actual approval or clarification IDs. An absent current approval can cite the historical approval and the current supplier contract, along with the requested follow-up. Use the CLI receipt's deterministic `order_id` as the link between the decision, action manifest and order report. No original-episode claim is established by a submitted action manifest.
