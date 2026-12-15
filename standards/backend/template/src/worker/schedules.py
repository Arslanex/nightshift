"""Zamanlanmış işler: ad -> (cron, işleyici). Akışlardaki `entry: schedule <ad>` bu tabloyla doğrulanır."""

SCHEDULES: dict = {
    # "cleanup": ("0 3 * * *", lambda c: c.downloads.cleanup()),
}
