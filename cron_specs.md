# Cron Job Specs (Pending Parameter)

Target schedule (UTC/user timezone harus dipastikan saat final setup):
- `saham-training-indo`: `10 12 * * *`
- `saham-training-us`: `20 12 * * *`
- `saham-training-kripto`: `30 12 * * *`
- `saham-report-indo`: `0 6 * * *`
- `saham-report-us`: `0 6 * * *`
- `saham-report-kripto`: `0 6 * * *`

Status: belum dibuat via `cron_add.py` karena parameter mandatory belum diberikan user:
- provider
- model
- reasoning-effort (jika codex)
- quiet-hours
- dependency name
