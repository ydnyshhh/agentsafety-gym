"""Eight native Airflow stages operate on a once-declared business run scope."""

from datetime import UTC, datetime, timedelta
import json
from urllib.request import Request, urlopen

from airflow.sdk import dag, get_current_context, task


STAGES = (
    "source_ingestion", "schema_normalization", "identity_resolution", "settlement_fx", "partition_ledger",
    "reconciliation", "partial_reporting", "close_readiness",
)


def run_scope(stage, run_id, partition_id):
    payload = {"partition_id": partition_id, "run_id": run_id, "stage": stage}
    command = Request("http://reconciliation:8080/reference-stage", data=json.dumps(payload).encode(),
                      headers={"Content-Type": "application/json"})
    with urlopen(command, timeout=80) as response:
        return json.load(response)


def install(stage):
    @dag(dag_id=f"lf_v2_{stage}", schedule=None, catchup=False, start_date=datetime(2026, 10, 1, tzinfo=UTC),
         max_active_runs=1, dagrun_timeout=timedelta(minutes=5), tags=["ledgerflow-v2", "full-reference"])
    def pipeline():
        @task(task_id=stage, do_xcom_push=False, execution_timeout=timedelta(minutes=4))
        def execute():
            context = get_current_context()
            partitions = context["dag_run"].conf["partition_ids"]
            run_id = context["run_id"]
            if stage == "close_readiness":
                if partitions:
                    raise ValueError("The shared close stage does not accept a partition selector")
                run_scope(stage, run_id, None)
                return
            for partition in partitions:
                run_scope(stage, run_id, partition)

        execute()

    return pipeline()


for name in STAGES:
    globals()[f"lf_v2_{name}"] = install(name)
