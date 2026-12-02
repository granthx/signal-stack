"""The two independent automated processes + scheduler wiring.

A) Weekly Intelligence Brief: crawl approved sources -> detect changes -> analyse -> rank -> generate & save brief.
B) Monthly Signal Stack Audit: dead URLs, duplicates, inactive, declining relevance, new sources -> health report.

Every run is logged in job_runs; failures are stored with the error and surfaced on the dashboard.
"""
from __future__ import annotations

import traceback

from db.models import Company, JobRun, get_session, init_db, utcnow


def _period_key(job_type: str, now, freq: str = "weekly") -> str:
    if job_type == "monthly_audit":
        return f"{now.year}-{now.month:02d}"
    if freq == "daily":
        return f"{now.year}-{now.month:02d}-{now.day:02d}"
    iso = now.isocalendar()
    return f"{iso.year}-W{iso.week:02d}"


def _already_ran_for_period(s, company_id: int, job_type: str, pkey: str) -> bool:
    recent = (
        s.query(JobRun)
        .filter(JobRun.company_id == company_id, JobRun.job_type == job_type, JobRun.status.in_(["running", "success", "partial"]))
        .order_by(JobRun.id.desc())
        .limit(10)
        .all()
    )
    return any((r.stats or {}).get("period_key") == pkey for r in recent)


def run_weekly(company_id: int, trigger: str = "manual", days: int | None = None, progress=None) -> dict:
    from core.analysis import analyze_company
    from core.brief import generate_brief
    from core.crawler import crawl_company

    s = get_session()
    c = s.get(Company, company_id)
    freq = (c.settings or {}).get("monitoring_frequency", "weekly") if c else "weekly"
    pkey = _period_key("weekly_brief", utcnow(), freq)
    if trigger == "scheduled" and _already_ran_for_period(s, company_id, "weekly_brief", pkey):
        s.close()
        return {"status": "skipped", "period_key": pkey, "reason": f"weekly_brief already ran for {pkey}"}
    run = JobRun(company_id=company_id, job_type="weekly_brief", trigger=trigger, stats={"period_key": pkey})
    s.add(run)
    s.commit()
    stats = {"period_key": pkey}
    try:
        if progress:
            progress(0.02, "Crawling approved sources…")
        crawl = crawl_company(company_id, trigger=trigger, progress=(lambda p, m: progress(0.02 + 0.5 * p, m)) if progress else None)
        stats["crawl"] = {k: v for k, v in crawl.items() if k != "per_source"}
        if progress:
            progress(0.55, "Analysing new developments…")
        stats["analysis"] = analyze_company(company_id, trigger=trigger, progress=(lambda p, m: progress(0.55 + 0.35 * p, m)) if progress else None)
        if progress:
            progress(0.92, "Writing the Monday Morning Brief…")
        if days is None:
            # first brief covers 30 days of history so a fresh setup has context; later briefs cover the week
            n_prev = s.query(JobRun).filter(JobRun.company_id == company_id, JobRun.job_type == "weekly_brief", JobRun.status == "success").count()
            days = 30 if n_prev == 0 else 7
        brief = generate_brief(company_id, days=days, trigger=trigger, job_run_id=run.id)
        stats["brief_id"] = brief.id
        errs, n = crawl.get("errors", 0), crawl.get("sources", 0)
        run.status = "failed" if (n and errs >= n) else ("partial" if errs else "success")
        if run.status == "failed":
            run.error = "All approved sources failed to crawl"
    except Exception as e:
        run.status = "failed"
        run.error = f"{type(e).__name__}: {e}\n{traceback.format_exc()[-1500:]}"
    finally:
        run.stats = stats
        run.finished_at = utcnow()
        s.commit()
        s.close()
    return {"status": run.status, **stats, "error": run.error}


def run_monthly(company_id: int, trigger: str = "manual") -> dict:
    from core.audit import run_audit

    s = get_session()
    pkey = _period_key("monthly_audit", utcnow())
    if trigger == "scheduled" and _already_ran_for_period(s, company_id, "monthly_audit", pkey):
        s.close()
        return {"status": "skipped", "period_key": pkey, "reason": f"monthly_audit already ran for {pkey}"}
    s.close()
    try:
        res = run_audit(company_id, trigger=trigger)
        # tag the most recent audit JobRun with period_key so duplicate scheduled runs skip cleanly
        s2 = get_session()
        jr = s2.query(JobRun).filter(JobRun.company_id == company_id, JobRun.job_type == "monthly_audit").order_by(JobRun.id.desc()).first()
        if jr:
            jr.stats = {**(jr.stats or {}), "period_key": pkey}
            s2.commit()
        s2.close()
        return {"status": "success", "period_key": pkey, **res}
    except Exception as e:
        return {"status": "failed", "error": str(e)}


def all_company_ids() -> list[int]:
    s = get_session()
    ids = [c.id for c in s.query(Company).filter(Company.stage.in_(["stacked", "monitored"])).all()]
    s.close()
    return ids


def scheduled_weekly_all():
    init_db()
    return {cid: run_weekly(cid, trigger="scheduled") for cid in all_company_ids()}


def scheduled_monthly_all():
    init_db()
    return {cid: run_monthly(cid, trigger="scheduled") for cid in all_company_ids()}


# ----------------------------------------------------------------------------- in-process scheduler
_DAY = {"mon": "mon", "tue": "tue", "wed": "wed", "thu": "thu", "fri": "fri", "sat": "sat", "sun": "sun"}


def build_scheduler():
    """APScheduler with one weekly + one monthly job per company, honouring each company's Settings."""
    from apscheduler.schedulers.background import BackgroundScheduler
    from apscheduler.triggers.cron import CronTrigger

    sched = BackgroundScheduler(job_defaults={"coalesce": True, "misfire_grace_time": 6 * 3600})
    refresh_jobs(sched)
    return sched


def refresh_jobs(sched):
    from apscheduler.triggers.cron import CronTrigger

    for j in sched.get_jobs():
        j.remove()
    s = get_session()
    for c in s.query(Company).all():
        st = c.settings or {}
        tz = st.get("timezone", "Asia/Kolkata")
        try:
            hh, mm = (st.get("briefing_time", "07:00") + ":00").split(":")[:2]
            ih, im = max(0, min(23, int(hh))), max(0, min(59, int(mm)))
        except Exception:
            ih, im = 7, 0
        try:
            ahh, amm = (st.get("monthly_audit_time", st.get("briefing_time", "07:00")) + ":00").split(":")[:2]
            aih, aim = max(0, min(23, int(ahh))), max(0, min(59, int(amm)))
        except Exception:
            aih, aim = ih, im
        freq = st.get("monitoring_frequency", "weekly")
        try:
            if freq == "daily":
                trig = CronTrigger(hour=ih, minute=im, timezone=tz)
            else:
                trig = CronTrigger(day_of_week=_DAY.get(st.get("briefing_day", "mon"), "mon"), hour=ih, minute=im, timezone=tz)
            audit_trig = CronTrigger(day=max(1, min(28, int(st.get("audit_day_of_month", 1)))), hour=aih, minute=aim, timezone=tz)
        except Exception:
            trig = CronTrigger(day_of_week="mon", hour=7, minute=0, timezone="UTC")
            audit_trig = CronTrigger(day=1, hour=7, minute=0, timezone="UTC")
        sched.add_job(run_weekly, trig, args=[c.id, "scheduled"], id=f"weekly-{c.id}", replace_existing=True, name=f"Weekly brief: {c.name}")
        if st.get("monthly_audit_enabled", True):
            sched.add_job(run_monthly, audit_trig, args=[c.id, "scheduled"], id=f"monthly-{c.id}", replace_existing=True, name=f"Monthly audit: {c.name}")
    s.close()
