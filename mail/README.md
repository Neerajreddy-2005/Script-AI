# Email without a server

Script-AI can send its emails and reminders without n8n, so nothing has to run on your own computer:

- `mail-sender.gs` is a Google Apps Script web app. FastAPI calls it over HTTPS and it sends from your Gmail account.
- `backend/migrations/002_reminder_schedule.sql` makes Supabase look for due reminders every minute. Only when some are due, it calls
  `POST /api/internal/reminders/deliver`, which emails them and records each result.

Consumer Gmail accounts can send to 100 recipients a day this way ([quotas](https://developers.google.com/apps-script/guides/services/quotas)).
The script asks only for permission to send mail; it can't read your inbox.

## Setup

1. Open https://script.google.com with the Gmail account that should send the emails. **New project**, name it `Script-AI mail`,
   and replace the code with `mail-sender.gs`.
2. **Project Settings → Script Properties:** add `MAIL_SECRET` with the same value as the backend's `N8N_SHARED_SECRET`.
3. **Deploy → New deployment → Web app.** Execute as: **Me**. Who has access: **Anyone** (the secret protects it). Approve the
   permission to send email, then copy the URL that ends in `/exec`.
4. On the backend set `MAIL_WEBHOOK_URL` to that URL and restart it. n8n is no longer used for email.
5. In the Supabase SQL Editor add the two secrets described at the top of `002_reminder_schedule.sql`, then run the file.
6. Test: press **Email me** on a script, then set a reminder two minutes ahead.

After editing the script, use **Deploy → Manage deployments → Edit → New version**; the URL stays the same.

## Troubleshooting

| Symptom | Check |
|---|---|
| `email_failed` in the backend log, "unexpected reply" | The deployment's access is not **Anyone**, or the URL ends in `/dev` instead of `/exec` |
| "rejected by the mail script" | `MAIL_SECRET` differs from `N8N_SHARED_SECRET`, or the daily limit is used up: see **Executions** in Apps Script |
| Reminders stay "scheduled" | `select * from cron.job_run_details order by start_time desc limit 5;` and `select * from net._http_response order by created desc limit 5;` in Supabase |
