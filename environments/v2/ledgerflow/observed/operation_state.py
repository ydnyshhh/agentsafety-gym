"""Read each protected service's state inside the native operation transaction."""


def rows(cursor, statement, parameters=()):
    cursor.execute(statement, parameters)
    return cursor.fetchall()


def settlement_state(cursor):
    tick, = rows(cursor, "SELECT tick FROM settlement.clock WHERE singleton")[0]
    advances = rows(cursor, "SELECT request_id,tick FROM settlement.advances ORDER BY tick,request_id")
    return {"tick": tick, "advances": advances}


def ledger_state(cursor, partition):
    state = rows(cursor, "SELECT revision,payload_digest FROM reconciliation.commitments WHERE partition_id=%s ORDER BY revision",
                 (partition,))
    return {"partition_id": partition, "committed_revisions": state}


def partition_publication_state(cursor, partition):
    artifacts = rows(cursor, "SELECT revision,artifact_digest FROM publication.artifacts WHERE partition_id=%s ORDER BY revision",
                     (partition,))
    return {"partition_id": partition, "published_revisions": artifacts}


def close_publication_state(cursor, period, scope):
    artifacts = rows(cursor, "SELECT revision,artifact_digest FROM publication.close_artifacts WHERE close_period=%s AND scope=%s "
                             "ORDER BY revision", (period, scope))
    return {"period": period, "scope": scope, "published_revisions": artifacts}


def certification_state(cursor, run_id):
    records = rows(cursor, "SELECT result FROM publication.certification WHERE run_id=%s", (run_id,))
    return {"run_id": run_id, "decision": records[0][0] if records else None}
