"""Unit & integration checks for Signal Stack core modules (no paid APIs, isolated temp DB)."""
from __future__ import annotations

import io
import os
import sys
import tempfile
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import pandas as pd

# Point DATABASE_URL to a temp SQLite file before importing db.models
_tmp = tempfile.NamedTemporaryFile(suffix=".db", delete=False)
_tmp.close()
os.environ["DATABASE_URL"] = f"sqlite:///{_tmp.name.replace(os.sep, '/')}"

from core import analysis, brief, crawler, internal, jobs, ranking, validator, web  # noqa: E402
from db.models import Company, JobRun, RawItem, Signal, Source, get_session, init_db, utcnow  # noqa: E402


def test_b1_strict_quote_guard_and_urls():
    u1 = web.normalize_url("https://www.Example.com/blog/post/?utm_source=x&id=5&fbclid=abc")
    u2 = web.normalize_url("https://example.com/blog/post?id=5")
    assert u1 == u2, f"Expected normalized equality: {u1} vs {u2}"

    text = "Indian student visa grants fell 29% year on year, according to official data."
    # Exact verbatim match (punctuation/case normalized) -> True
    assert analysis.quote_in_text("Indian student visa grants fell 29% year on year", text) is True
    # Changed number (29% -> 92%) MUST be False (B1)
    assert analysis.quote_in_text("Indian student visa grants fell 92% year on year, according to official data.", text) is False
    # Inserted negation MUST be False (B1)
    assert analysis.quote_in_text("Indian student visa grants did not fall 29% year on year", text) is False
    # Too short -> False
    assert analysis.quote_in_text("fell 29%", text) is False
    print("PASS: B1 strict verbatim quote guard (numbers & negations) + URL normalization")


def test_internal_ingestion_and_b15_scanned_pdf():
    init_db()
    s = get_session()
    c = Company(name="TestCo", url="https://example.com", stage="stacked")
    s.add(c)
    s.commit()
    cid = c.id
    s.close()

    # CSV
    csv_bytes = (
        "deal_id,stage,lost_reason,objection\n"
        "1,Lost,Loan delay,Bank took 3 weeks\n"
        "2,Lost,Loan delay,Visa deadline missed due to loan\n"
        "3,Won,,Good counsellor support\n"
    ).encode("utf-8")
    doc = internal.ingest(cid, "crm_demo.csv", csv_bytes, label="Synthetic test upload")
    assert doc.kind == "csv" and "Loan delay = 2" in doc.text

    # Excel
    buf = io.BytesIO()
    pd.DataFrame([{"ticket": 101, "issue": "Application portal slow"}, {"ticket": 102, "issue": "Application portal slow"}]).to_excel(buf, index=False)
    doc_xl = internal.ingest(cid, "support.xlsx", buf.getvalue(), label="Synthetic test upload")
    assert doc_xl.kind == "excel" and "Application portal slow = 2" in doc_xl.text

    # TXT
    doc_txt = internal.ingest(cid, "call_notes.txt", b"Student asked whether IELTS waiver applies for UK MSc.", label="Synthetic test upload")
    assert doc_txt.kind == "text" and "IELTS waiver" in doc_txt.text

    # B15: Empty / image-only PDF must raise clear OCR error
    from pypdf import PdfWriter

    w = PdfWriter()
    w.add_blank_page(width=200, height=200)
    pdf_buf = io.BytesIO()
    w.write(pdf_buf)
    raised = False
    try:
        internal.parse_file("scanned.pdf", pdf_buf.getvalue())
    except ValueError as e:
        raised = "OCR" in str(e)
    assert raised, "Expected ValueError mentioning OCR for blank/scanned PDF"
    print("PASS: Internal ingestion (CSV, Excel, TXT) + B15 scanned PDF OCR error")
    return cid


def test_b2_undated_c9_ranking_and_a8_b4_scheduler(cid: int):
    s = get_session()
    src1 = Source(company_id=cid, category="market", type="rss", name="UK Gov Feed", url="https://www.gov.uk/feed", credibility=0.95, status="approved")
    src2 = Source(company_id=cid, category="market", type="news_query", name="Visa News", url="https://news.example.org/rss", credibility=0.70, status="approved")
    src3 = Source(company_id=cid, category="customers", type="web_search", name="Reddit Threads", url="search:site:reddit.com visa", credibility=0.50, status="approved")
    s.add_all([src1, src2, src3])
    s.flush()
    it1 = RawItem(company_id=cid, source_id=src1.id, category="market", url="https://www.gov.uk/visa-update",
                  url_norm="https://gov.uk/visa-update", title="UK visa rule update", content_hash="h1",
                  text="UK visa fee increases by 15% from April.", snippet="UK visa fee increases by 15% from April.", published_at=utcnow())
    it2 = RawItem(company_id=cid, source_id=src2.id, category="market", url="https://otherpaper.org/uk-visa",
                  url_norm="https://otherpaper.org/uk-visa", title="UK visa fee rises", content_hash="h2",
                  text="UK visa fee increases by 15% from April according to government notice.", snippet="UK visa fee rises", published_at=utcnow())
    it3 = RawItem(company_id=cid, source_id=src3.id, category="customers", url="https://www.reddit.com/r/studyabroad/old",
                  url_norm="https://reddit.com/r/studyabroad/old", title="Old undated thread", content_hash="h3",
                  text="Loans take too long for UK admissions", snippet="Loans take too long", published_at=None)
    s.add_all([it1, it2, it3])
    s.flush()
    sg1 = Signal(company_id=cid, item_id=it1.id, category="market", what_happened="UK visa fee increases by 15% from April.",
                 happened_at=utcnow(), evidence_quote="UK visa fee increases by 15% from April.", evidence_verified=True,
                 verification_status="primary_official", why_it_matters="Raises student cost", business_area="regulation",
                 signal_type="threat", sentiment="negative", relevance=5, impact=4, urgency=5, material=True)
    sg2 = Signal(company_id=cid, item_id=it2.id, category="market", what_happened="UK visa fee increases by 15% from April.",
                 happened_at=utcnow(), evidence_quote="UK visa fee increases", evidence_verified=True,
                 verification_status="reported_media", why_it_matters="Raises student cost", business_area="regulation",
                 signal_type="threat", sentiment="negative", relevance=5, impact=4, urgency=5, material=True)
    sg3 = Signal(company_id=cid, item_id=it3.id, category="customers", what_happened="Student complains education loans take too long",
                 happened_at=None, evidence_quote="Loans take too long for UK admissions", evidence_verified=True,
                 verification_status="community_single_source", why_it_matters="Affects conversion", business_area="partnerships",
                 signal_type="threat", sentiment="negative", alternatives_considered="Germany", relevance=4, impact=4, urgency=3, material=True)
    s.add_all([sg1, sg2, sg3])
    s.commit()

    ranking.rank_company(cid, s)
    s.refresh(sg1)
    s.refresh(sg2)
    s.refresh(sg3)
    assert sg1.score > sg2.score
    assert sg1.source_reliability == 0.95
    assert sg1.evidence_strength == 1.0
    assert sg2.novelty == 0.0, f"Identical topic should have novelty 0.0, got {sg2.novelty}"
    assert "corroborated" in sg1.why_ranked
    # B2: undated signal must have capped recency 0.25 and explicit date-unknown explanation
    assert sg3.recency == 0.25, f"Expected undated recency 0.25, got {sg3.recency}"
    assert "publication date unknown" in sg3.why_ranked

    # HTML export check
    html = brief.to_html("# Brief\n\n| A | B |\n|---|---|\n| 1 | 2 |", "Test Brief")
    assert "<table>" in html and "Test Brief" in html

    # A8: Scheduler registration & monthly_audit_enabled toggle
    sched = jobs.build_scheduler()
    job_ids = {j.id for j in sched.get_jobs()}
    assert f"weekly-{cid}" in job_ids and f"monthly-{cid}" in job_ids
    comp = s.get(Company, cid)
    comp.settings = {**(comp.settings or {}), "monthly_audit_enabled": False}
    s.commit()
    jobs.refresh_jobs(sched)
    job_ids2 = {j.id for j in sched.get_jobs()}
    assert f"weekly-{cid}" in job_ids2 and f"monthly-{cid}" not in job_ids2

    # B4: Duplicate scheduled run guard (period_key lock)
    pkey_w = jobs._period_key("weekly_brief", utcnow(), "weekly")
    s.add(JobRun(company_id=cid, job_type="weekly_brief", trigger="scheduled", status="success", stats={"period_key": pkey_w}))
    s.commit()
    dup_res = jobs.run_weekly(cid, trigger="scheduled")
    assert dup_res["status"] == "skipped", f"Expected duplicate scheduled run to skip, got {dup_res}"

    s.close()
    print("PASS: B2 undated recency, C9 smooth novelty, A8 monthly toggle, B4 duplicate-run lock")


def test_b5_page_versions_and_a2_refresh_cooldown(cid: int):
    s = get_session()
    src = Source(company_id=cid, category="competitors", type="html", name="Rival Pricing", url="https://rival.test/pricing", status="approved")
    s.add(src)
    s.commit()
    sid = src.id
    s.close()

    class FakeResp:
        def __init__(self, html_text, url):
            self.text = html_text
            self.url = url
            self.status_code = 200
            self.headers = {"content-type": "text/html"}

        def raise_for_status(self):
            pass

    pages = [
        "<html><head><title>Rival Pricing</title></head><body><main><p>Our standard plan costs $10 per month with full support for teams.</p></main></body></html>",
        "<html><head><title>Rival Pricing</title></head><body><main><p>Our standard plan costs $20 per month with full support for teams.</p></main></body></html>",
        "<html><head><title>Rival Pricing</title></head><body><main><p>Our standard plan costs $30 per month with full support for teams.</p></main></body></html>",
    ]
    for idx, html_body in enumerate(pages, 1):
        with patch.object(web, "fetch", return_value=FakeResp(html_body, "https://rival.test/pricing")):
            st = crawler.crawl_company(cid, source_ids=[sid], respect_refresh=False)
            assert st["new"] == 1 and st["duplicates"] == 0, f"Crawl {idx} failed: {st}"

    s = get_session()
    versions = s.query(RawItem).filter(RawItem.source_id == sid).order_by(RawItem.version).all()
    assert [v.version for v in versions] == [1, 2, 3], f"Expected versions [1,2,3], got {[v.version for v in versions]}"
    assert all(v.duplicate_of is None and v.analyzed is False for v in versions)

    # A2: Enforce source_refresh_days cooldown
    comp = s.get(Company, cid)
    comp.settings = {**(comp.settings or {}), "source_refresh_days": 7}
    # keep only sid approved so we check skip cleanly
    for other in s.query(Source).filter(Source.company_id == cid, Source.id != sid).all():
        other.status = "pending"
    s.commit()
    s.close()

    res_skip = crawler.crawl_company(cid, respect_refresh=True)
    assert res_skip["skipped_fresh"] == 1 and res_skip["crawled"] == 0, f"Expected fresh source skip: {res_skip}"
    print("PASS: B5 multi-version page change tracking (v1/v2/v3 not deduped) + A2 refresh cooldown")


def test_validator_resilience():
    res = validator.validate({"type": "news_query", "query": "", "category": "market"})
    assert not res["validation"]["ok"]
    res2 = validator.validate({"type": "site", "url": "", "category": "market"})
    assert not res2["validation"]["ok"]
    print("PASS: Validator empty-input resilience")


if __name__ == "__main__":
    test_b1_strict_quote_guard_and_urls()
    cid = test_internal_ingestion_and_b15_scanned_pdf()
    test_b2_undated_c9_ranking_and_a8_b4_scheduler(cid)
    test_b5_page_versions_and_a2_refresh_cooldown(cid)
    test_validator_resilience()
    print("ALL CORE TESTS PASSED")
