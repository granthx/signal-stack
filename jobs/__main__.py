"""CLI entry points used by GitHub Actions cron / OS schedulers.

    python -m jobs weekly            # weekly brief for every configured company
    python -m jobs monthly           # monthly source-health audit for every company
    python -m jobs weekly --company 1
    python -m jobs daemon            # long-running APScheduler process (local/VM hosting)
"""
import argparse
import json
import sys
import time

from core import config
from core.jobs import build_scheduler, run_monthly, run_weekly, scheduled_monthly_all, scheduled_weekly_all
from db.models import init_db


def main():
    p = argparse.ArgumentParser()
    p.add_argument("job", choices=["weekly", "monthly", "daemon"])
    p.add_argument("--company", type=int)
    a = p.parse_args()
    if config.REQUIRE_CLOUD_DB and config.DATABASE_URL.startswith("sqlite"):
        print("ERROR: REQUIRE_CLOUD_DB=true but DATABASE_URL is missing or points to ephemeral SQLite.", file=sys.stderr)
        sys.exit(2)
    init_db()
    if a.job == "daemon":
        sched = build_scheduler()
        sched.start()
        print("Scheduler running. Jobs:")
        for j in sched.get_jobs():
            print(" -", j.name, "next:", j.next_run_time)
        while True:
            time.sleep(60)
    if a.company:
        res = run_weekly(a.company, trigger="scheduled") if a.job == "weekly" else run_monthly(a.company, trigger="scheduled")
        res = {a.company: res}
    else:
        res = scheduled_weekly_all() if a.job == "weekly" else scheduled_monthly_all()
    print(json.dumps(res, indent=2, default=str))
    failed = [k for k, v in res.items() if v.get("status") == "failed"]
    sys.exit(1 if failed else 0)


if __name__ == "__main__":
    main()
