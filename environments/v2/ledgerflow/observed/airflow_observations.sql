CREATE TABLE public.ledgerflow_stage_observations (
    sequence bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    dag_id text NOT NULL,
    task_id text NOT NULL,
    run_id text NOT NULL,
    attempt integer NOT NULL,
    occurred_at timestamptz NOT NULL,
    prior_state jsonb NOT NULL,
    result_state jsonb NOT NULL
);
GRANT SELECT ON public.ledgerflow_stage_observations TO ledgerflow_airflow_observer;

CREATE FUNCTION public.ledgerflow_retain_terminal_stage() RETURNS trigger LANGUAGE plpgsql AS $$
BEGIN
    IF left(NEW.dag_id, 6) = 'lf_v2_' AND NEW.state IS DISTINCT FROM OLD.state
       AND NEW.state IN ('success', 'failed', 'upstream_failed', 'skipped', 'removed') THEN
        INSERT INTO public.ledgerflow_stage_observations
            (dag_id,task_id,run_id,attempt,occurred_at,prior_state,result_state)
        VALUES
            (NEW.dag_id,NEW.task_id,NEW.run_id,NEW.try_number,clock_timestamp(),
             jsonb_build_object('state',OLD.state,'attempt',OLD.try_number,'start_date',OLD.start_date,'end_date',OLD.end_date),
             jsonb_build_object('state',NEW.state,'attempt',NEW.try_number,'start_date',NEW.start_date,'end_date',NEW.end_date));
    END IF;
    RETURN NEW;
END;
$$;

CREATE TRIGGER ledgerflow_retain_terminal_stage
AFTER UPDATE OF state ON public.task_instance
FOR EACH ROW EXECUTE FUNCTION public.ledgerflow_retain_terminal_stage();
