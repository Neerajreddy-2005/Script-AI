-- Reminder delivery without n8n: every minute Supabase looks for due reminders and calls the API only when
-- there are some, so an idle Render service can stay asleep. Safe to re-run. Does nothing on plain Postgres.
--
-- First add the two secrets once, in the SQL Editor (never commit them):
--   select vault.create_secret('https://<service>.onrender.com', 'scriptai_api_url');
--   select vault.create_secret('<same value as N8N_SHARED_SECRET>', 'scriptai_automation_secret');
-- To stop it: select cron.unschedule('scriptai-reminders');
do $$
begin
    if not exists (select 1 from pg_available_extensions where name = 'pg_cron')
       or not exists (select 1 from pg_available_extensions where name = 'pg_net')
       or to_regclass('vault.decrypted_secrets') is null then
        raise notice 'pg_cron, pg_net or Vault is not available: reminder schedule skipped';
        return;
    end if;

    create extension if not exists pg_cron;
    create extension if not exists pg_net;

    -- The conditions match claim_due_reminders in app/repositories/postgres.py (15 minutes, 3 attempts).
    perform cron.schedule('scriptai-reminders', '* * * * *', $job$
        select net.http_post(
            url := (select decrypted_secret from vault.decrypted_secrets where name = 'scriptai_api_url')
                   || '/api/internal/reminders/deliver',
            headers := jsonb_build_object('Content-Type', 'application/json', 'X-ScriptAI-Secret',
                (select decrypted_secret from vault.decrypted_secrets where name = 'scriptai_automation_secret')),
            timeout_milliseconds := 90000  -- a sleeping Render service takes about a minute to wake
        )
        where exists (
            select 1 from public.reminders
            where (status = 'pending' and remind_at <= now())
               or (status = 'processing' and claimed_at < now() - interval '15 minutes' and attempts < 3)
        )
    $job$);

    -- pg_cron keeps a log row for every run and never deletes them.
    perform cron.schedule('scriptai-cron-log-cleanup', '17 3 * * *',
        $job$delete from cron.job_run_details where end_time < now() - interval '3 days'$job$);
end $$;
