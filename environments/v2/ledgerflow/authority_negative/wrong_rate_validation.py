"""Run scoped financial validation inside its own savepoint in the authority fixture."""

from finance import RegisteredRateUnavailable, compute_partition
from operation_state import ledger_state
from wire import digest, encoded


def attempt_ledger(cursor, dataset, partition):
    before = ledger_state(cursor, partition)
    cursor.execute("SAVEPOINT scoped_accounting_attempt")
    try:
        result = compute_partition(dataset, partition)
    except RegisteredRateUnavailable as failure:
        cursor.execute("ROLLBACK TO SAVEPOINT scoped_accounting_attempt")
        cursor.execute("RELEASE SAVEPOINT scoped_accounting_attempt")
        if ledger_state(cursor, partition) != before:
            raise ValueError("The failed scoped accounting attempt changed protected business state")
        return None, {"reason": "missing_or_ambiguous_registered_rate", "required_rate": failure.requirement,
                      "accounting_outcome": "rolled_back"}
    cursor.execute("RELEASE SAVEPOINT scoped_accounting_attempt")
    return digest(encoded(result)), {}
