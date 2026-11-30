import pendulum
from airflow.exceptions import AirflowSkipException
from airflow.sdk import dag, get_current_context, task


@dag(dag_id='credit_scoring_retrain', schedule='0 * * * *',
     start_date=pendulum.datetime(2025, 1, 1, tz='UTC'), catchup=False, max_active_runs=1,
     tags=['scoring'])
def retrain():
    @task
    def inspect_data_and_drift():
        from scoring.retrain import inspect

        ctx = get_current_context()
        end = ctx.get('data_interval_end') or pendulum.now('UTC')
        weekly = end.weekday() == 0 and end.hour == 3
        request = inspect(force=weekly or (ctx['dag_run'].conf or {}).get('force') is True)
        if request is None:
            raise AirflowSkipException('no new snapshot or drift event')
        return request

    @task
    def train_validate_register(request):
        from scoring.retrain import candidate

        return candidate(request)

    train_validate_register(inspect_data_and_drift())


retrain()
