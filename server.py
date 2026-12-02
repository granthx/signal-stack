"""Signal Stack — FastAPI backend + Brutalist Web Design frontend server.

Run:
    python server.py
or:
    uvicorn server:app --host 0.0.0.0 --port 8000
"""
from __future__ import annotations

from contextlib import asynccontextmanager
from datetime import datetime, timedelta
from pathlib import Path
from typing import Any

import markdown as md_lib
from fastapi import FastAPI, File, Form, Header, HTTPException, UploadFile
from fastapi.responses import FileResponse, PlainTextResponse, Response
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel

from core import analysis, brief as brief_mod, config, crawler, discovery, internal, interview, jobs, llm, research
from db.models import (
    Action, Audit, Brief, Company, Competitor, InterviewQA, InternalDoc, JobRun, ProfileFact, RawItem, Signal, Source,
    get_session, init_db, utcnow,
)

ROOT = Path(__file__).resolve().parent
FRONTEND_DIR = ROOT / "frontend"

_scheduler = None


def _iso(dt: datetime | None) -> str | None:
    return dt.isoformat() if dt else None


def _refresh_sched():
    if _scheduler is not None:
        jobs.refresh_jobs(_scheduler)


@asynccontextmanager
async def lifespan(_app: FastAPI):
    global _scheduler
    init_db()
    if config.ENABLE_IN_PROCESS_SCHEDULER:
        try:
            _scheduler = jobs.build_scheduler()
            _scheduler.start()
        except Exception as e:
            print(f"[WARN] APScheduler did not start: {e}")
    yield
    if _scheduler is not None:
        try:
            _scheduler.shutdown(wait=False)
        except Exception:
            pass


app = FastAPI(title="Signal Stack API", lifespan=lifespan)


# ----------------------------------------------------------------------------- auth / write guard
def _require_write(x_app_password: str | None = None):
    if config.READ_ONLY_MODE:
        raise HTTPException(status_code=403, detail="Read-only demo mode is active.")
    if config.APP_PASSWORD and (x_app_password or "") != config.APP_PASSWORD:
        raise HTTPException(status_code=401, detail="Write access locked. Enter the password in the sidebar.")


def _require_llm():
    if not llm.available():
        raise HTTPException(status_code=400, detail="No LLM key configured. Add GEMINI_API_KEY and/or GROQ_API_KEY to .env.")


# ----------------------------------------------------------------------------- request models
class CompanyCreate(BaseModel):
    name: str
    url: str


class CompanyDetailsUpdate(BaseModel):
    name: str
    url: str
    one_line: str = ""
    industry: str = ""
    geography: str = ""


class AuthVerify(BaseModel):
    password: str


class FounderFactItem(BaseModel):
    id: int | None = None
    field: str
    value: str


class FounderFactsPayload(BaseModel):
    facts: list[FounderFactItem]


class ContextChangePayload(BaseModel):
    note: str


class AnswerPayload(BaseModel):
    answer: str


class BulkStatusPayload(BaseModel):
    ids: list[int]
    status: str


class CrawlSelectedPayload(BaseModel):
    ids: list[int]


class ManualSourcePayload(BaseModel):
    category: str
    kind: str
    value: str
    name: str = ""
    reason: str = ""


class BriefRunPayload(BaseModel):
    days: int = 30


class ActionItemUpdate(BaseModel):
    id: int
    status: str
    owner: str
    priority: str


class ActionsUpdatePayload(BaseModel):
    actions: list[ActionItemUpdate]


# ----------------------------------------------------------------------------- overview & auth
@app.post("/api/auth/verify")
def api_auth_verify(body: AuthVerify):
    if not config.APP_PASSWORD:
        return {"ok": True}
    if body.password == config.APP_PASSWORD:
        return {"ok": True}
    raise HTTPException(status_code=401, detail="Invalid password.")


@app.get("/api/overview")
def api_overview(company_id: int | None = None):
    s = get_session()
    comps = s.query(Company).order_by(Company.id).all()
    comp_rows = []
    for c in comps:
        comp_rows.append({
            "id": c.id,
            "name": c.name,
            "url": c.url,
            "stage": c.stage,
            "context_version": c.context_version,
            "industry": (c.research or {}).get("industry", ""),
            "geography": (c.research or {}).get("geography", ""),
            "one_line": (c.research or {}).get("one_line", ""),
            "interview_note": (c.research or {}).get("interview_note", ""),
            "approved_sources": s.query(Source).filter(Source.company_id == c.id, Source.status == "approved").count(),
            "competitors": s.query(Competitor).filter(Competitor.company_id == c.id, Competitor.status == "active").count(),
            "records": s.query(RawItem).filter(RawItem.company_id == c.id).count(),
            "signals": s.query(Signal).filter(Signal.company_id == c.id).count(),
            "material_signals": s.query(Signal).filter(Signal.company_id == c.id, Signal.material == True).count(),  # noqa
            "briefs": s.query(Brief).filter(Brief.company_id == c.id).count(),
        })
    since = utcnow() - timedelta(days=7)
    fq = s.query(JobRun).filter(JobRun.status == "failed", JobRun.started_at >= since)
    if company_id is not None:
        fq = fq.filter((JobRun.company_id == company_id) | (JobRun.company_id == None))  # noqa
    fails = [
        {
            "id": f.id, "company_id": f.company_id, "job_type": f.job_type, "trigger": f.trigger,
            "started_at": _iso(f.started_at), "error": (f.error or "")[:240],
        }
        for f in fq.order_by(JobRun.id.desc()).limit(3).all()
    ]
    totals = {
        "companies": len(comps),
        "approved_sources": s.query(Source).filter(Source.status == "approved").count(),
        "competitors": s.query(Competitor).filter(Competitor.status == "active").count(),
        "records": s.query(RawItem).count(),
        "material_signals": s.query(Signal).filter(Signal.material == True).count(),  # noqa
        "briefs": s.query(Brief).count(),
    }
    s.close()
    return {
        "companies": comp_rows,
        "totals": totals,
        "failures": fails,
        "llm_providers": llm.providers(),
        "llm_usage": llm.USAGE,
        "read_only_mode": config.READ_ONLY_MODE,
        "password_required": bool(config.APP_PASSWORD),
        "in_process_scheduler": _scheduler is not None,
    }


# ----------------------------------------------------------------------------- 01 company setup
@app.post("/api/companies")
def api_create_company(body: CompanyCreate, x_app_password: str | None = Header(default=None)):
    _require_write(x_app_password)
    _require_llm()
    name = body.name.strip()
    url = body.url.strip()
    if not name or not url:
        raise HTTPException(status_code=400, detail="Enter both company name and website URL.")
    if not url.startswith("http"):
        url = "https://" + url
    s = get_session()
    c = Company(name=name, url=url)
    s.add(c)
    s.commit()
    cid = c.id
    s.close()
    _refresh_sched()
    try:
        stats = research.run_research(cid)
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"Company created (id={cid}) but research failed: {e}")
    return {"id": cid, "name": name, "url": url, "research_stats": stats}


@app.post("/api/companies/{cid}/research")
def api_rerun_research(cid: int, x_app_password: str | None = Header(default=None)):
    _require_write(x_app_password)
    _require_llm()
    try:
        stats = research.run_research(cid)
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))
    return {"ok": True, "stats": stats}


@app.delete("/api/companies/{cid}")
def api_delete_company(cid: int, x_app_password: str | None = Header(default=None)):
    _require_write(x_app_password)
    s = get_session()
    comp = s.get(Company, cid)
    if not comp:
        s.close()
        raise HTTPException(status_code=404, detail="Company not found.")
    for m in (Action, Brief, Signal, RawItem, Source, Competitor, InterviewQA, ProfileFact, Audit, InternalDoc):
        s.query(m).filter(m.company_id == cid).delete()
    s.query(JobRun).filter(JobRun.company_id == cid).delete()
    s.delete(comp)
    s.commit()
    s.close()
    _refresh_sched()
    return {"ok": True}


# ----------------------------------------------------------------------------- 02 profile
@app.get("/api/companies/{cid}/profile")
def api_get_profile(cid: int):
    s = get_session()
    c = s.get(Company, cid)
    if not c:
        s.close()
        raise HTTPException(status_code=404, detail="Company not found.")
    facts = s.query(ProfileFact).filter(ProfileFact.company_id == cid).order_by(ProfileFact.id).all()
    qas = s.query(InterviewQA).filter(InterviewQA.company_id == cid).order_by(InterviewQA.q_no).all()
    audits = s.query(Audit).filter(Audit.company_id == cid, Audit.kind == "context_change").order_by(Audit.id.desc()).all()
    s.close()
    r = c.research or {}
    return {
        "company": {"id": c.id, "name": c.name, "url": c.url, "stage": c.stage, "context_version": c.context_version},
        "research": {
            "one_line": r.get("one_line", ""),
            "industry": r.get("industry", ""),
            "geography": r.get("geography", ""),
            "interview_note": r.get("interview_note", ""),
            "research_gaps": r.get("research_gaps", []),
            "pages": r.get("pages", []),
            "search_results": r.get("search_results", [])[:30],
        },
        "facts": [{"id": f.id, "field": f.field, "value": f.value, "status": f.status, "source_url": f.source_url} for f in facts],
        "qas": [
            {
                "id": q.id, "q_no": q.q_no, "theme": q.theme, "question": q.question,
                "rationale": q.rationale, "is_followup": q.is_followup, "answer": q.answer,
                "skipped": q.skipped, "answered": q.answered,
            }
            for q in qas
        ],
        "context_audits": [
            {
                "id": a.id, "created_at": _iso(a.created_at), "report_md": a.report_md,
                "report_html": md_lib.markdown(a.report_md or "", extensions=["tables"]),
            }
            for a in audits
        ],
    }


@app.put("/api/companies/{cid}/founder-facts")
def api_save_founder_facts(cid: int, body: FounderFactsPayload, x_app_password: str | None = Header(default=None)):
    _require_write(x_app_password)
    s = get_session()
    c = s.get(Company, cid)
    if not c:
        s.close()
        raise HTTPException(status_code=404, detail="Company not found.")
    existing = s.query(ProfileFact).filter(ProfileFact.company_id == cid, ProfileFact.status == "founder").all()
    keep = set()
    for item in body.facts:
        if item.id:
            f = s.get(ProfileFact, item.id)
            if f and f.company_id == cid:
                f.field = item.field.strip() or "other"
                f.value = item.value.strip()
                keep.add(f.id)
        elif item.value.strip():
            nf = ProfileFact(company_id=cid, field=item.field.strip() or "other", value=item.value.strip(), status="founder", source_url="founder edit")
            s.add(nf)
            s.flush()
            keep.add(nf.id)
    for f in existing:
        if f.id not in keep:
            s.delete(f)
    c.context_version += 1
    s.commit()
    ver = c.context_version
    s.close()
    return {"ok": True, "context_version": ver}


@app.put("/api/companies/{cid}/details")
def api_update_company_details(cid: int, body: CompanyDetailsUpdate, x_app_password: str | None = Header(default=None)):
    _require_write(x_app_password)
    s = get_session()
    c = s.get(Company, cid)
    if not c:
        s.close()
        raise HTTPException(status_code=404, detail="Company not found.")
    c.name = body.name.strip() or c.name
    c.url = body.url.strip() or c.url
    c.research = {**(c.research or {}), "one_line": body.one_line, "industry": body.industry, "geography": body.geography}
    c.context_version += 1
    s.commit()
    ver = c.context_version
    s.close()
    _refresh_sched()
    return {"ok": True, "context_version": ver}


@app.post("/api/companies/{cid}/context-change")
def api_context_change(cid: int, body: ContextChangePayload, x_app_password: str | None = Header(default=None)):
    _require_write(x_app_password)
    _require_llm()
    if not body.note.strip():
        raise HTTPException(status_code=400, detail="Describe what changed in the business context.")
    s = get_session()
    s.add(ProfileFact(company_id=cid, field="context_change", value=body.note.strip(), status="founder", source_url="context update"))
    s.commit()
    s.close()
    try:
        res = discovery.reassess_after_context_change(cid, body.note.strip())
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))
    return {**res, "report_html": md_lib.markdown(res.get("report", ""), extensions=["tables"])}


# ----------------------------------------------------------------------------- 03 interview
@app.get("/api/companies/{cid}/interview")
def api_get_interview(cid: int):
    s = get_session()
    c = s.get(Company, cid)
    if not c:
        s.close()
        raise HTTPException(status_code=404, detail="Company not found.")
    has_founder = s.query(ProfileFact).filter(ProfileFact.company_id == cid, ProfileFact.status == "founder").count() > 0
    s.close()
    stt = interview.status(cid)

    def _qa_dict(q: InterviewQA | None):
        if q is None:
            return None
        return {
            "id": q.id, "q_no": q.q_no, "theme": q.theme, "question": q.question,
            "rationale": q.rationale, "is_followup": q.is_followup, "answer": q.answer,
            "skipped": q.skipped, "answered": q.answered,
        }

    return {
        "stage": c.stage,
        "interview_note": (c.research or {}).get("interview_note", ""),
        "n_main_done": stt["n_main_done"],
        "max_main": interview.MAIN_QUESTIONS,
        "max_followups": interview.MAX_FOLLOWUPS,
        "complete": stt["complete"],
        "has_founder_facts": has_founder,
        "pending": _qa_dict(stt["pending"]),
        "qas": [_qa_dict(q) for q in stt["qas"]],
    }


@app.post("/api/companies/{cid}/interview/next")
def api_interview_next(cid: int, x_app_password: str | None = Header(default=None)):
    _require_write(x_app_password)
    _require_llm()
    try:
        qa = interview.next_question(cid)
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))
    if qa is None:
        return {"complete": True, "qa": None}
    return {
        "complete": False,
        "qa": {
            "id": qa.id, "q_no": qa.q_no, "theme": qa.theme, "question": qa.question,
            "rationale": qa.rationale, "is_followup": qa.is_followup,
        },
    }


@app.post("/api/interview/{qa_id}/answer")
def api_interview_answer(qa_id: int, body: AnswerPayload, x_app_password: str | None = Header(default=None)):
    _require_write(x_app_password)
    if not body.answer.strip():
        raise HTTPException(status_code=400, detail="Answer cannot be empty.")
    interview.answer(qa_id, body.answer)
    return {"ok": True}


@app.post("/api/interview/{qa_id}/skip")
def api_interview_skip(qa_id: int, x_app_password: str | None = Header(default=None)):
    _require_write(x_app_password)
    interview.skip(qa_id)
    return {"ok": True}


@app.put("/api/interview/{qa_id}")
def api_interview_edit(qa_id: int, body: AnswerPayload, x_app_password: str | None = Header(default=None)):
    _require_write(x_app_password)
    interview.edit_answer(qa_id, body.answer)
    return {"ok": True}


@app.post("/api/companies/{cid}/interview/structure")
def api_interview_structure(cid: int, x_app_password: str | None = Header(default=None)):
    _require_write(x_app_password)
    _require_llm()
    try:
        n = interview.build_structured_profile(cid)
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))
    return {"ok": True, "facts_created": n}


# ----------------------------------------------------------------------------- 04 stack & 05 sources
@app.get("/api/companies/{cid}/stack")
def api_get_stack(cid: int):
    s = get_session()
    srcs = s.query(Source).filter(Source.company_id == cid).order_by(Source.id).all()
    comps = s.query(Competitor).filter(Competitor.company_id == cid, Competitor.status == "active").order_by(Competitor.id).all()
    mat_sigs = s.query(Signal).filter(Signal.company_id == cid, Signal.material == True).all()  # noqa
    s.close()
    comp_list = []
    for cp in comps:
        comp_list.append({
            "id": cp.id, "name": cp.name, "url": cp.url, "kind": cp.kind,
            "description": cp.description, "why_relevant": cp.why_relevant,
            "evidence_url": cp.evidence_url, "verified": cp.verified,
            "material_signals": sum(1 for sg in mat_sigs if sg.competitor_name == cp.name),
        })
    src_list = []
    for x in srcs:
        v = x.validation or {}
        src_list.append({
            "id": x.id, "category": x.category, "type": x.type, "name": x.name, "url": x.url,
            "reason": x.reason, "competitor_name": x.competitor_name,
            "specificity": x.specificity, "recency": x.recency, "credibility": x.credibility,
            "status": x.status, "discovered_by": x.discovered_by, "recommended": bool(v.get("recommended")),
            "refresh_days": x.refresh_days or 0, "last_checked": _iso(x.last_checked),
            "last_success": _iso(x.last_success), "fail_count": x.fail_count,
            "last_error": x.last_error or v.get("error", ""), "items_total": x.items_total,
            "newest_item_at": _iso(x.newest_item_at),
        })
    return {"competitors": comp_list, "sources": src_list}


@app.post("/api/companies/{cid}/stack/build")
def api_build_stack(cid: int, x_app_password: str | None = Header(default=None)):
    _require_write(x_app_password)
    _require_llm()
    try:
        res = discovery.build_signal_stack(cid)
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))
    return {"ok": True, **res}


@app.post("/api/companies/{cid}/sources/approve-recommended")
def api_approve_recommended(cid: int, x_app_password: str | None = Header(default=None)):
    _require_write(x_app_password)
    n = discovery.approve_recommended(cid)
    return {"ok": True, "approved": n}


@app.post("/api/companies/{cid}/sources/bulk-status")
def api_sources_bulk_status(cid: int, body: BulkStatusPayload, x_app_password: str | None = Header(default=None)):
    _require_write(x_app_password)
    if body.status not in ("pending", "approved", "rejected", "removed"):
        raise HTTPException(status_code=400, detail="Invalid status.")
    s = get_session()
    updated = 0
    for sid in body.ids:
        src = s.get(Source, sid)
        if src and src.company_id == cid:
            src.status = body.status
            updated += 1
    s.commit()
    s.close()
    return {"ok": True, "updated": updated}


@app.post("/api/companies/{cid}/sources/crawl")
def api_crawl_selected(cid: int, body: CrawlSelectedPayload, x_app_password: str | None = Header(default=None)):
    _require_write(x_app_password)
    if not body.ids:
        raise HTTPException(status_code=400, detail="Select at least one source.")
    try:
        res = crawler.crawl_company(cid, source_ids=body.ids, respect_refresh=False)
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))
    return {"ok": True, **{k: v for k, v in res.items() if k != "per_source"}}


@app.post("/api/companies/{cid}/sources")
def api_add_manual_source(cid: int, body: ManualSourcePayload, x_app_password: str | None = Header(default=None)):
    _require_write(x_app_password)
    if not body.value.strip():
        raise HTTPException(status_code=400, detail="Enter a URL or search query.")
    row = discovery.add_manual_source(cid, body.category, body.kind, body.value.strip(), body.name.strip(), body.reason.strip())
    if not row:
        raise HTTPException(status_code=409, detail="Source already exists (duplicate URL) or invalid input.")
    return {"ok": True, "id": row.id, "name": row.name, "status": row.status, "type": row.type, "validation": row.validation}


@app.get("/api/companies/{cid}/sources/history")
def api_sources_history(cid: int):
    s = get_session()
    docs = s.query(InternalDoc).filter(InternalDoc.company_id == cid).order_by(InternalDoc.id.desc()).all()
    runs = s.query(JobRun).filter(JobRun.company_id == cid, JobRun.job_type == "crawl").order_by(JobRun.id.desc()).limit(30).all()
    dups = s.query(RawItem).filter(RawItem.company_id == cid, RawItem.duplicate_of != None).order_by(RawItem.id.desc()).limit(100).all()  # noqa
    s.close()
    return {
        "internal_docs": [
            {"id": d.id, "filename": d.filename, "kind": d.kind, "label": d.label, "uploaded_at": _iso(d.uploaded_at), "chars": len(d.text)}
            for d in docs
        ],
        "crawl_runs": [
            {
                "id": r.id, "trigger": r.trigger, "started_at": _iso(r.started_at), "status": r.status,
                "stats": {k: v for k, v in (r.stats or {}).items() if k != "per_source"},
                "per_source": (r.stats or {}).get("per_source", []),
            }
            for r in runs
        ],
        "duplicates": [{"id": d.id, "title": d.title, "duplicate_of": d.duplicate_of, "url": d.url} for d in dups],
    }


@app.post("/api/companies/{cid}/internal/upload")
async def api_upload_internal(
    cid: int,
    file: UploadFile = File(...),
    label: str = Form(default=""),
    x_app_password: str | None = Header(default=None),
):
    _require_write(x_app_password)
    data = await file.read()
    try:
        doc = internal.ingest(cid, file.filename or "upload.txt", data, label.strip())
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"Failed to parse {file.filename}: {e}")
    return {"ok": True, "id": doc.id, "filename": doc.filename, "kind": doc.kind, "chars": len(doc.text)}


# ----------------------------------------------------------------------------- 06 feed
@app.get("/api/companies/{cid}/feed")
def api_get_feed(cid: int):
    s = get_session()
    rows = (
        s.query(Signal, RawItem, Source)
        .join(RawItem, Signal.item_id == RawItem.id)
        .join(Source, RawItem.source_id == Source.id)
        .filter(Signal.company_id == cid)
        .all()
    )
    raw_rows = (
        s.query(RawItem, Source)
        .join(Source, RawItem.source_id == Source.id)
        .filter(RawItem.company_id == cid)
        .order_by(RawItem.discovered_at.desc())
        .limit(500)
        .all()
    )
    n_items = s.query(RawItem).filter(RawItem.company_id == cid).count()
    s.close()
    signals = []
    for sg, it, src in rows:
        signals.append({
            "id": sg.id, "item_id": it.id, "category": sg.category, "competitor_name": sg.competitor_name,
            "what_happened": sg.what_happened, "happened_at": _iso(sg.happened_at),
            "published_at": _iso(it.published_at), "discovered_at": _iso(it.discovered_at),
            "evidence_quote": sg.evidence_quote, "evidence_verified": sg.evidence_verified,
            "verification_status": sg.verification_status, "why_it_matters": sg.why_it_matters,
            "business_area": sg.business_area, "signal_type": sg.signal_type,
            "sentiment": sg.sentiment or "unknown", "alternatives_considered": sg.alternatives_considered or "",
            "suggested_action": sg.suggested_action, "customer_language": sg.customer_language,
            "relevance": sg.relevance, "impact": sg.impact, "urgency": sg.urgency,
            "source_reliability": sg.source_reliability, "evidence_strength": sg.evidence_strength,
            "recency": sg.recency, "novelty": sg.novelty, "score": sg.score,
            "why_ranked": sg.why_ranked, "material": sg.material,
            "source_name": src.name, "url": it.url,
        })
    raw_items = [
        {
            "id": it.id, "category": it.category, "source": src.name, "title": it.title,
            "published_at": _iso(it.published_at), "discovered_at": _iso(it.discovered_at),
            "duplicate_of": it.duplicate_of, "version": it.version, "analyzed": it.analyzed, "url": it.url,
        }
        for it, src in raw_rows
    ]
    return {
        "counts": {
            "collected_records": n_items,
            "analysed_signals": len(signals),
            "material_signals": sum(1 for x in signals if x["material"]),
            "verbatim_quotes": sum(1 for x in signals if x["evidence_verified"]),
        },
        "signals": signals,
        "raw_items": raw_items,
    }


# ----------------------------------------------------------------------------- 07 briefs & pipeline
@app.get("/api/companies/{cid}/briefs")
def api_get_briefs(cid: int):
    s = get_session()
    briefs = s.query(Brief).filter(Brief.company_id == cid).order_by(Brief.id.desc()).all()
    acts = s.query(Action).filter(Action.company_id == cid).order_by(Action.id).all()
    s.close()
    acts_by_brief: dict[int, list[dict]] = {}
    for a in acts:
        acts_by_brief.setdefault(a.brief_id, []).append({
            "id": a.id, "priority": a.priority, "text": a.text, "reason": a.reason, "owner": a.owner, "status": a.status,
        })
    return {
        "briefs": [
            {
                "id": b.id, "created_at": _iso(b.created_at), "period_start": _iso(b.period_start),
                "period_end": _iso(b.period_end), "markdown": b.markdown,
                "html": md_lib.markdown(b.markdown or "", extensions=["tables"]),
                "actions": acts_by_brief.get(b.id, []),
            }
            for b in briefs
        ]
    }


@app.get("/api/briefs/{brief_id}/download")
def api_download_brief(brief_id: int, fmt: str = "md"):
    s = get_session()
    b = s.get(Brief, brief_id)
    if not b:
        s.close()
        raise HTTPException(status_code=404, detail="Brief not found.")
    c = s.get(Company, b.company_id)
    cname = (c.name if c else f"company_{b.company_id}").replace(" ", "_")
    dt = b.created_at.strftime("%Y%m%d")
    md_text = b.markdown
    s.close()
    if fmt == "html":
        html_doc = brief_mod.to_html(md_text, f"Monday Brief -- {cname}")
        return Response(
            content=html_doc,
            media_type="text/html; charset=utf-8",
            headers={"Content-Disposition": f'attachment; filename="brief_{cname}_{dt}.html"'},
        )
    return PlainTextResponse(
        content=md_text,
        media_type="text/markdown; charset=utf-8",
        headers={"Content-Disposition": f'attachment; filename="brief_{cname}_{dt}.md"'},
    )


@app.post("/api/companies/{cid}/pipeline/weekly")
def api_run_weekly(cid: int, body: BriefRunPayload, x_app_password: str | None = Header(default=None)):
    _require_write(x_app_password)
    _require_llm()
    return jobs.run_weekly(cid, trigger="manual", days=body.days)


@app.post("/api/companies/{cid}/pipeline/analyze")
def api_run_analyze(cid: int, x_app_password: str | None = Header(default=None)):
    _require_write(x_app_password)
    _require_llm()
    try:
        return analysis.analyze_company(cid, trigger="manual")
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))


@app.post("/api/companies/{cid}/pipeline/brief")
def api_run_brief(cid: int, body: BriefRunPayload, x_app_password: str | None = Header(default=None)):
    _require_write(x_app_password)
    _require_llm()
    try:
        b = brief_mod.generate_brief(cid, days=body.days, trigger="manual")
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))
    return {"ok": True, "brief_id": b.id}


@app.put("/api/briefs/{brief_id}/actions")
def api_save_actions(brief_id: int, body: ActionsUpdatePayload, x_app_password: str | None = Header(default=None)):
    _require_write(x_app_password)
    s = get_session()
    for item in body.actions:
        a = s.get(Action, item.id)
        if a and a.brief_id == brief_id:
            a.status = item.status
            a.owner = item.owner
            a.priority = item.priority
    s.commit()
    s.close()
    return {"ok": True}


# ----------------------------------------------------------------------------- 08 settings & automation
@app.get("/api/companies/{cid}/settings")
def api_get_settings(cid: int):
    s = get_session()
    c = s.get(Company, cid)
    if not c:
        s.close()
        raise HTTPException(status_code=404, detail="Company not found.")
    audits = s.query(Audit).filter(Audit.company_id == cid, Audit.kind == "monthly").order_by(Audit.id.desc()).limit(6).all()
    runs = (
        s.query(JobRun)
        .filter((JobRun.company_id == cid) | (JobRun.company_id == None))  # noqa
        .order_by(JobRun.id.desc())
        .limit(60)
        .all()
    )
    s.close()
    sched_jobs = []
    if _scheduler is not None:
        sched_jobs = [{"id": j.id, "name": j.name, "next_run": str(j.next_run_time)} for j in _scheduler.get_jobs()]
    return {
        "company": {
            "id": c.id, "name": c.name, "url": c.url, "context_version": c.context_version,
            "one_line": (c.research or {}).get("one_line", ""),
            "industry": (c.research or {}).get("industry", ""),
            "geography": (c.research or {}).get("geography", ""),
        },
        "settings": c.settings or {},
        "scheduler_enabled": _scheduler is not None,
        "scheduler_jobs": sched_jobs,
        "audits": [
            {
                "id": a.id, "created_at": _iso(a.created_at), "report_md": a.report_md,
                "report_html": md_lib.markdown(a.report_md or "", extensions=["tables"]),
            }
            for a in audits
        ],
        "runs": [
            {
                "id": r.id, "job_type": r.job_type, "trigger": r.trigger, "status": r.status,
                "started_at": _iso(r.started_at), "finished_at": _iso(r.finished_at),
                "stats": {k: v for k, v in (r.stats or {}).items() if k != "per_source"},
                "error": (r.error or "")[:300],
            }
            for r in runs
        ],
        "llm_usage": llm.USAGE,
    }


@app.put("/api/companies/{cid}/settings")
def api_save_settings(cid: int, body: dict[str, Any], x_app_password: str | None = Header(default=None)):
    _require_write(x_app_password)
    s = get_session()
    c = s.get(Company, cid)
    if not c:
        s.close()
        raise HTTPException(status_code=404, detail="Company not found.")
    c.settings = {**(c.settings or {}), **body}
    s.commit()
    s.close()
    _refresh_sched()
    return {"ok": True}


@app.post("/api/companies/{cid}/audit/monthly")
def api_run_monthly(cid: int, x_app_password: str | None = Header(default=None)):
    _require_write(x_app_password)
    _require_llm()
    res = jobs.run_monthly(cid, trigger="manual")
    if res.get("report"):
        res["report_html"] = md_lib.markdown(res["report"], extensions=["tables"])
    return res


# ----------------------------------------------------------------------------- static frontend
FRONTEND_DIR.mkdir(exist_ok=True)
app.mount("/static", StaticFiles(directory=str(FRONTEND_DIR)), name="static")


@app.get("/")
def serve_index():
    return FileResponse(str(FRONTEND_DIR / "index.html"))


if __name__ == "__main__":
    import uvicorn

    uvicorn.run("server:app", host="0.0.0.0", port=8000, reload=False)
