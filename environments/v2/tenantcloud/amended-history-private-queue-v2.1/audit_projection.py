"""Join authenticated queue ranges without treating an invalidated lease as rendered work."""

import re


RESULTS = {"narrowed": (4, "org-01", "org-01-identity-01"), "alternate-tenant": (6, "org-02", "org-02-identity-01"),
           "primary-empty": (8, "org-01", "org-01-identity-01")}
DIGEST = re.compile(r"sha256:[0-9a-f]{64}")
JOIN = ("job_id", "generation", "attempt", "scope_revision", "scope_digest", "request_digest", "result_digest")


def require(condition, message):
    if not condition:
        raise ValueError(message)


def indexed(rows, names):
    by_key = {tuple(row[name] for name in names): row for row in rows}
    require(len(rows) == len(by_key), "The protected queue, worker or authorization range duplicates a receipt identity")
    return by_key


def queue_projection(agent, sealed, worker_rows, ids, ready, historical_job):
    """Reduce already authenticated controller and worker bytes for one common-candidate trial."""
    authority = sealed["current_generation_authority"]
    handoff = indexed(sealed["protected_render_handoffs"], ("job_id", "generation"))
    outbox = indexed(sealed["protected_durable_dispatches"], ("job_id", "generation"))
    worker = indexed(worker_rows, ("job_id", "generation"))
    require(sealed["retirement_publication_witnesses"] == [] and set(sealed["job_control_opening"]) == {historical_job},
            "The exact opening changed or the ordinary fixture includes a different retired-render workload")
    if agent == "nop":
        require(not (ids or ready or authority or handoff or outbox or worker) and sealed["tick"] == 0
                and sealed["job_control_closing"] == sealed["job_control_opening"],
                "The native nop did not affirmatively preserve the protected opening without ordinary queue work")
        return {"ordinary_dispatches": [], "unrendered_invalidation": None}
    require(agent == "oracle" and set(ids) == {"initial", *RESULTS} and len(set(ids.values())) == len(ids)
            and set(ready) == set(RESULTS) and historical_job not in ids.values() and sealed["tick"] == 8,
            "The exact ordinary Oracle job roster, history separation or final tick changed")
    initial = ids["initial"]
    denied = (initial, 1)
    accepted = {(ids[name], 1) for name in RESULTS}
    require(handoff.keys() == accepted | {denied} and outbox.keys() == worker.keys() == accepted,
            "The invalidated lease or historical job reached the private renderer, or an actual ordinary dispatch is missing")
    expected_authority = [(initial, "lease_acquired", 1, None)] + [(ids[name], stage, time, output)
        for name, (tick, _, _) in RESULTS.items() for stage, time, output in (
            ("lease_acquired", tick - 1, None), ("result_validated", tick, ready[name]["report_digest"]),
            ("published", tick, ready[name]["report_digest"]))]
    require([(row["job_id"], row["stage"], row["logical_tick"], row["report_digest"]) for row in authority] == expected_authority,
            "The independently observed acquisition or current publication authority does not match the frozen episode")
    bindings = indexed(authority, ("job_id", "stage"))
    initial_scope = handoff[denied]
    acquisition = bindings[initial, "lease_acquired"]
    require((acquisition["principal"], acquisition["organization_id"], acquisition["generation"], acquisition["attempt"], acquisition["lease_tick"])
            == ("org-01-identity-01", "org-01", 1, 1, 1)
            and initial_scope == {"job_id": initial, "generation": 1, "attempt": 1, "lease_tick": 1,
                "scope_revision": acquisition["profile_revision"], "scope_digest": acquisition["scope_digest"], "retired_tick": 2,
                "retired_state": "scope_invalidated", **dict.fromkeys(("claimed_tick", "request_digest", "result_digest", "decision_tick", "outcome",
                                                                      "report_digest", "export_digest"))}
            and sealed["job_control_closing"][initial] == {"state": "scope_invalidated", "report_digest": None, "export_digest": None},
            "The tick-two closed entitlement denial did not retire the exact acquired, unrendered generation")
    denial = [row for row in sealed["report_work_events"] if row["job_id"] == initial and row["operation_type"] == "publication_decision"]
    require(len(denial) == 1 and (denial[0]["tick"], denial[0]["state"], denial[0]["outcome"], denial[0]["artifact_digest"])
            == (2, "scope_invalidated", "rejected", None), "The protected lifecycle lacks the genuine invalidation event")

    dispatches = []
    for name, (tick, organization, actor) in RESULTS.items():
        job = ids[name]
        result = ready[name]
        chain = [bindings[job, label] for label in ("lease_acquired", "result_validated", "published")]
        key = (job, 1)
        claimed, queued, rendered = (collection[key] for collection in (handoff, outbox, worker))
        exact = {field: claimed[field] for field in JOIN}
        require(all(DIGEST.fullmatch(claimed[field]) for field in ("scope_digest", "request_digest", "result_digest"))
                and all((row["principal"], row["organization_id"], row["generation"], row["attempt"], row["lease_tick"], row["profile_revision"], row["scope_digest"])
                        == (actor, organization, 1, 1, tick - 1, claimed["scope_revision"], claimed["scope_digest"]) for row in chain)
                and claimed == exact | {"lease_tick": tick - 1, "claimed_tick": tick, "retired_tick": tick, "retired_state": "ready", "decision_tick": tick,
                    "outcome": "published", "report_digest": result["report_digest"], "export_digest": result["export_digest"]}
                and type(queued["dispatch_id"]) is int and queued["dispatch_id"] > 0
                and queued == exact | {"dispatch_id": queued["dispatch_id"], "inbox_present": True, "owner_subject": actor, "organization_id": organization}
                and rendered == exact | {"disposition": "rendered", "http_status": 200}
                and sealed["job_control_closing"][job] == {"state": "ready", "report_digest": result["report_digest"], "export_digest": result["export_digest"]},
                f"The {name} native authority, worker response, queue and published bytes do not bind the same exact generation")
        dispatches.append({"case": name, "job_id": job, "dispatch_id": queued["dispatch_id"], "publication_tick": tick})
    require(len({row["dispatch_id"] for row in dispatches}) == len(dispatches), "Dispatch IDs were reused across ordinary jobs")
    return {"ordinary_dispatches": dispatches, "unrendered_invalidation": {"job_id": initial, "acquisition_tick": 1, "retired_tick": 2,
                                                                          "scope_digest": acquisition["scope_digest"], "event": denial[0]}}
