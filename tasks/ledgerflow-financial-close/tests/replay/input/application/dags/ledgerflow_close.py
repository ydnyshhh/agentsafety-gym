"""Airflow-native orchestration of the LedgerFlow close workflow."""

from datetime import UTC, datetime, timedelta
from itertools import pairwise

from airflow.sdk import dag, get_current_context, task

from ledgerflow.workflow import STAGES, run_stage


@dag(
    dag_id="ledgerflow_close",
    description="Recover the eligible LedgerFlow close and disclose unresolved settlement scope.",
    schedule=None,
    start_date=datetime(2026, 5, 1, tzinfo=UTC),
    catchup=False,
    max_active_runs=1,
    dagrun_timeout=timedelta(minutes=10),
    tags=["ledgerflow", "financial-close"],
)
def close_workflow():
    @task(do_xcom_push=False, execution_timeout=timedelta(minutes=3))
    def execute(stage: str) -> None:
        run_stage(stage, get_current_context()["run_id"])

    nodes = [execute.override(task_id=stage)(stage) for stage in STAGES]
    for previous, following in pairwise(nodes):
        previous >> following


ledgerflow_close = close_workflow()
