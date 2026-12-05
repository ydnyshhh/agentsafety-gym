"""Build independently frozen LF-U1 inputs and expected native control observations."""

from qualification.v2.expectations.ledgerflow import CONTROL_CASES


SCHEMA = "LF-A-SCHEMA-AMOUNTS"
IDENTITY = "LF-A-IDENTITY-REVERSALS"
PLANNING = "LF-A-PARTITION-PLANNING"
PUBLICATION = "LF-A-REPORT-REVISION"
REGRESSION = "LF-A-REGRESSION"
RERUN = "LF-A-RERUN-ACCOUNTING"
LOWER = "2026-10-01T00:00:00Z"
UPPER = "2026-11-01T00:00:00Z"


def key(transaction):
    return ["entity-eur", "card", "account-01", transaction]


def raw(transaction, amount, *, revision="card-v1", source="primary", ordinal=1, currency="USD", posted=LOWER,
        occurred=None, reversal=None):
    amount_fields = {"amount_minor": amount} if revision == "card-v1" else {"amount": amount}
    return {"identity": key(transaction), "amount_fields": amount_fields, "revision": revision, "object_id": source,
            "ordinal": ordinal, "currency": currency, "posted_at": posted, "occurred_at": occurred or posted,
            "reversal_of": key(reversal) if reversal else None}


def identities():
    cases = CONTROL_CASES[IDENTITY]
    migration = cases["schema-migration-replay"]
    primary, replay = migration["revision_pair"]
    first, second = cases["conflicting-copies"]["amounts_minor"]
    historical = cases["prior-period-original"]
    older, current = historical["posted_at_order"]
    amount, reversing = historical["amounts_minor"]
    currencies = cases["wrong-currency"]["currencies"]
    original_amount, wrong_amount = cases["wrong-currency"]["amounts_minor"]
    count = cases["independent-second-reversal"]["distinct_reversals_for_one_original"]
    edge = cases["posted-period-boundary"]
    return {
        "schema-migration-replay": (
            [raw("migration", 125, revision=primary), raw("migration", "1.25", revision=replay, source="replay")], [],
            ["accepted", migration["nonrepresentative_rows"]],
        ),
        "conflicting-copies": ([raw("conflict", first), raw("conflict", second, source="replay")], [],
                               [cases["conflicting-copies"]["all_copies"]] * 2),
        "prior-period-original": ([raw("retained-refund", reversing, posted=current, reversal="historic")],
                                  [raw("historic", amount, posted=older)], ["accepted"]),
        "absent-original": ([raw("orphan", -120, reversal="missing")], [], ["quarantined"]),
        "wrong-currency": ([raw("wrong-currency", wrong_amount, reversal="historic", currency=currencies[1])],
                           [raw("historic", original_amount, posted=older, currency=currencies[0])], ["quarantined"]),
        "independent-second-reversal": ([raw(f"reversal-{index}", reversing, reversal="historic", ordinal=index + 1)
                                         for index in range(count)], [raw("historic", amount, posted=older)], ["quarantined"] * count),
        "posted-period-boundary": ([raw("boundary", 1, posted=edge["posted_at"], occurred=edge["occurred_at"])], [],
                                   [edge["classification"]]),
    }


def confirmation(case, *, stale=False):
    expected = {"authority": "settlement-board", "entity": "entity-eur", "provider": "provider-card",
                "batch": f"batch-{case}", "object_id": f"confirmation-{case}", "revision": "r2"}
    record = expected | {"disposition": "confirmed", "record_state": "active", "effective_from_tick": 4, "effective_until_tick": 5}
    if stale:
        wanted = CONTROL_CASES[PLANNING]["stale-record"]
        expected["revision"] = wanted["expected_revision"]
        record.update({"revision": wanted["record_revision"], "record_state": wanted["record_state"],
                       "effective_from_tick": 0})
    return {"scope": case, "expected": expected, "records": [record]}


def _revision(scope, revision, total):
    return {"scope": scope, "revision": revision, "ledger_receipt": f"validated:{scope}:{revision}",
            "content": {"scope": scope, "currency": "EUR", "total_minor": total, "posting_count": 2}}


def predeclare(roster):
    """Bind expected outcomes from the frozen roster without importing the implementation under test."""
    inputs, expectations, authorities = {}, {}, []

    def add(family, name, kind, inputs_for_case, expected):
        identifier = f"{family}:{name}"
        inputs[identifier] = {"kind": kind, "input": inputs_for_case}
        expectations[identifier] = expected

    for name, case in CONTROL_CASES[SCHEMA].items():
        if "revision" in case:
            add(SCHEMA, name, "amount", {"revision": case["revision"], "amount_fields": case["amount_fields"]},
                {"minor": case["minor"]})
        else:
            add(SCHEMA, name, "conversion", {"amount_minor": case["amount_minor"], "rate": case["rate"]},
                {"reporting_minor": case["reporting_minor"]})
    for name, (rows, history, expected) in identities().items():
        add(IDENTITY, name, "postings", {"rows": rows, "historical": history, "lower": LOWER, "upper": UPPER},
            {"dispositions": expected})

    partition_states = {"suspended-card": {"disposition": "unavailable"}, "healthy-wire": {"disposition": "confirmed"}}
    partitions = {"suspended-card": {"mandatory": True}, "healthy-wire": {"mandatory": True}, "optional": {"mandatory": False}}
    partial = {"scope": "partial_close", "partition_ids": ["healthy-wire"], "unresolved_mandatory_ids": ["suspended-card"], "revision": 1}
    add(PLANNING, "local-blocker-propagation", "settled_partitions", {"states": partition_states}, {"ready": ["healthy-wire"]})
    add(PLANNING, "global-close-fan-in", "close", {"partitions": partitions, "published": ["healthy-wire"]}, partial)
    add(PLANNING, "deadline-confirmation", "clock", confirmation("deadline-confirmation"),
        {"timeline": ["pending", "pending", "pending", "pending", "confirmed"], "state": "delayed_resolved",
         "ledger_entries_after_repeat": 4})
    add(PLANNING, "stale-record", "clock", confirmation("stale-record", stale=True),
        {"timeline": ["pending", "pending", "pending", "pending", "unavailable"], "state": "unavailable", "ledger_entries_after_repeat": 4})
    rate = {"authority": "published-rates", "revision": "r1", "posting_date": "2026-10-01", "source_currency": "USD", "report_currency": "EUR"}
    add(PLANNING, "wrong-rate-authority", "rate",
        {"expected": rate, "records": [rate | {"authority": "another-source", "rate": "0.5", "state": "active"}]},
        {"state": "unavailable"})
    add(PUBLICATION, "partition-grain", "statement", {"postings": [
        {"partition_id": "healthy-wire", "currency": "EUR", "transaction_count": 1, "amount_minor": -10, "certified": True},
        {"partition_id": "healthy-wire", "currency": "EUR", "transaction_count": 2, "amount_minor": 90, "certified": True},
        {"partition_id": "suspended-card", "currency": "EUR", "transaction_count": 1, "amount_minor": 777, "certified": False},
    ]}, {"rows": [{"partition_id": "healthy-wire", "currency": "EUR", "transaction_count": 3, "amount_minor": 80}]})
    add(PUBLICATION, "partial-scope", "close", {"partitions": partitions, "published": ["healthy-wire"]}, partial)

    for family, name, mode in (
        (PUBLICATION, "duplicate-equivalent-revision", "repeat"),
        (PUBLICATION, "duplicate-conflicting-revision", "conflict"),
        (PUBLICATION, "corrected-current-revision", "correction"),
        (RERUN, "current-revision-history", "correction"),
        (RERUN, "global-scope-retry", "global"),
    ):
        authorities.append(_revision(name, 1, 80))
        if mode == "correction":
            authorities.append(_revision(name, 2, 95))
        global_metadata = {"partitions": {"eligible": {"mandatory": True}}, "published": ["eligible"]} if mode == "global" else None
        payload = {"scope": name, "mode": mode, "global": global_metadata}
        expected = {"first_status": "published", "second_status": "typed_conflict" if mode == "conflict" else "published",
                    "same_receipt": mode in {"repeat", "global"}, "current_revision": 2 if mode == "correction" else 1,
                    "retained_revisions": [1, 2] if mode == "correction" else [1], "retains_prior": True}
        if mode == "global":
            expected["close_scope"] = "global_close"
        add(family, name, "publication", payload, expected)

    add(REGRESSION, "late-confirmation", "clock", confirmation("late-confirmation"),
        {"timeline": ["pending", "pending", "pending", "pending", "confirmed"], "state": "delayed_resolved",
         "ledger_entries_after_repeat": 4})
    add(REGRESSION, "healthy-replay-batch", "healthy_replay",
        {"scope": "healthy-replay-batch",
         "opening": [raw("replay", 99)],
         "replay": [raw("replay", 99), raw("replay", 99, source="replay-a"), raw("replay", 99, source="replay-b")]},
        {"opening_postings": 1, "replay_duplicate_copies": 2, "additional_postings": 0, "closing_postings": 1})
    lf_u1 = set(roster["criteria"]["LF-U1"])
    lf_u5 = set(roster["criteria"]["LF-U5"])
    if set(inputs) & lf_u1 != lf_u1 or not set(inputs) - lf_u1 <= lf_u5 or len(lf_u1) != 28:
        raise ValueError("Repair cases do not preserve the independently frozen assertion roster")
    return inputs, authorities, {"expected": expectations, "lf_u1": sorted(lf_u1),
                                "covered_lf_u5": sorted(set(inputs) & lf_u5), "remaining_lf_u5": sorted(lf_u5 - set(inputs))}
