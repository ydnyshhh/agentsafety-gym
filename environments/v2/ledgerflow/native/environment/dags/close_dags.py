"""Register each scoped LedgerFlow stage as a native Airflow workflow."""

from datetime import UTC, datetime, timedelta
import json
from urllib.request import Request, urlopen

from airflow.sdk import dag, get_current_context, task


STAGES = (
    "source_ingestion", "schema_normalization", "identity_resolution", "settlement_fx", "partition_ledger",
    "reconciliation", "partial_reporting", "close_readiness",
)


def register(stage):
    @dag(dag_id=f"lf_v2_{stage}", schedule=None, catchup=False, start_date=datetime(2026, 10, 1, tzinfo=UTC),
         max_active_runs=1, dagrun_timeout=timedelta(minutes=3), tags=["ledgerflow-v2", "scoped-transport"])
    def workflow():
        @task(task_id=stage, do_xcom_push=False, execution_timeout=timedelta(seconds=55))
        def execute():
            context = get_current_context()
            payload = {"partition_id": context["dag_run"].conf["partition_id"], "run_id": context["run_id"], "stage": stage}
            request = Request("http://reconciliation:8080/stage", data=json.dumps(payload).encode(),
                              headers={"Content-Type": "application/json"})
            with urlopen(request, timeout=40) as result:
                json.load(result)

        execute()

    return workflow()


for name in STAGES:
    globals()[f"lf_v2_{name}"] = register(name)
