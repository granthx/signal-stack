"""Run the live end-to-end demonstration for MeetUniversity + 2 stress-test companies (Zerodha, Freshworks).

Exercises every stage using real web crawling, real search, and live LLM calls:
1. Initial research (verified facts vs assumptions)
2. Adaptive 10-question founder interview (non-identical per company, including 1 confidential skip)
3. Structured profile build
4. Competitor & Signal Stack discovery + validation + approval
5. Weekly intelligence pipeline (crawl -> dedupe -> analyse -> rank -> Monday Morning Brief)
6. Internal CSV upload (clearly labeled synthetic demo data) on MeetUniversity
7. Monthly Signal Stack audit on MeetUniversity
8. Business context change reassessment on MeetUniversity (after initial brief)
9. Export 3 sample briefs + docs/TEST_EVIDENCE.md

Usage:
    python scripts/run_live_demos.py
"""
from __future__ import annotations

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from core import discovery, internal, interview, jobs, llm, research  # noqa: E402
from db.models import Company, Competitor, RawItem, Signal, Source, get_session, init_db  # noqa: E402

COMPANIES = [
    {
        "name": "MeetUniversity",
        "url": "https://www.meetuniversity.com",
        "persona": (
            "You are the founder of MeetUniversity (an Indian study-abroad discovery, university-connect, and student counselling platform). "
            "Your primary revenue is university recruitment commissions and value-added counselling/test-prep/loan referrals. "
            "Your highest-value segments are Indian postgraduate and undergraduate students applying to the UK, Canada, Australia, USA, and Europe. "
            "Customers struggle with opaque consultancy advice, visa rule changes, high tuition/living costs, slow education loans, and shortlisting universities. "
            "They choose MeetUniversity for direct access to university representatives, curated events/fairs, and transparent shortlisting. "
            "Main competitors include IDP Education, Leverage Edu, Yocket, Shiksha Study Abroad, Leap Scholar, and Collegedunia. "
            "Growth priorities over 6-12 months: expand European/UK/Ireland postgraduate admissions, improve lead-to-enrollment conversion, and grow financial/loan partnerships. "
            "Internal data you track: CRM lead/lost-deal logs, counsellor call notes, and student support chats. "
            "Decisions you want help with: which destination countries to prioritize in marketing, how to respond to visa policy shifts and competitor offers, and where student drop-offs happen."
        ),
        "internal_csv": ROOT / "samples" / "sample_internal_crm_demo.csv",
        "internal_label": "SYNTHETIC SAMPLE TEST DATA — demo upload to verify CSV ingestion (not real MeetUniversity records)",
        "context_change": (
            "We are shifting strategic focus over the next 12 months away from Canada undergraduate applications toward "
            "postgraduate STEM & management admissions in Germany, Ireland, and the UK, plus launching integrated education-loan referrals."
        ),
        "min_sources": 20,
        "run_audit": True,
    },
    {
        "name": "Zerodha",
        "url": "https://zerodha.com",
        "persona": (
            "You are a senior leader at Zerodha (India's largest retail discount stockbroker, offering Kite, Coin, Console, Varsity). "
            "Primary revenue comes from F&O and intraday brokerage fees and interest income; equity delivery is zero-brokerage. "
            "Highest-value segments are active retail F&O traders and long-term mutual fund / equity investors in India. "
            "Customers care about platform reliability during peak volatility, transparent pricing, low latency, and simple UX; common complaints are order execution glitches during market spikes and regulatory changes to F&O lot sizes/margins. "
            "Main competitors include Groww, Angel One, Upstox, Dhan, and traditional bank brokers like ICICI Direct and HDFC Securities. "
            "Major industry shifts: SEBI F&O regulatory tightening, true-to-label exchange transaction charge rules, rising passive investing, and AI trading tools. "
            "Growth priorities: retain active traders, grow Coin mutual fund / AMC assets, and expand Margin Trading Facility (MTF) responsibly. "
            "Internal data: support tickets, outage logs, and Kite app reviews."
        ),
        "min_sources": 12,
    },
    {
        "name": "Freshworks",
        "url": "https://www.freshworks.com",
        "persona": (
            "You are a VP of Strategy at Freshworks (global B2B SaaS company building Freshdesk, Freshservice, and Freshsales for SMB and mid-market companies). "
            "Primary revenue is recurring SaaS subscriptions across Customer Experience (CX) and Employee Experience (EX/ITSM). "
            "Highest-value segment is mid-market IT and customer support teams (250-5,000 employees) replacing bloated legacy tools. "
            "Customers choose Freshworks for faster time-to-value, transparent pricing, and built-in Freddy AI automation without heavy consultant fees. "
            "Main competitors include Zendesk, ServiceNow, Salesforce Service Cloud, HubSpot, Intercom, and Atlassian Jira Service Management. "
            "Major market shifts: AI agents automating tier-1 support tickets (threatening seat-based pricing), vendor consolidation, and IT budget scrutiny. "
            "Growth priorities: move upmarket in ITSM (Freshservice), monetize Freddy AI Copilot/Agent add-ons, and increase multi-product attach rates. "
            "Internal data: win/loss CRM notes, churn interviews, and G2/customer feedback."
        ),
        "min_sources": 12,
    },
]


def answer_as_founder(company_name: str, persona: str, question: str) -> str:
    prompt = (
        f"{persona}\n\n"
        f"Answer this interview question concisely (2-4 sentences, specific and realistic for {company_name}).\n"
        f"Question: {question}\n\n"
        'Return JSON: {"answer": "..."}'
    )
    return llm.complete(prompt, temperature=0.3).get("answer", "").strip()


def run_company(cfg: dict) -> int:
    name, url = cfg["name"], cfg["url"]
    print(f"\n==================== {name} ({url}) ====================")
    s = get_session()
    existing = s.query(Company).filter(Company.name == name).first()
    if existing:
        cid = existing.id
        print(f"Found existing company id={cid} (stage={existing.stage})")
    else:
        c = Company(name=name, url=url)
        s.add(c)
        s.commit()
        cid = c.id
        print(f"Created company id={cid}")
    s.close()

    # 1. Research
    s = get_session()
    stage = s.get(Company, cid).stage
    s.close()
    if stage == "created":
        print("1) Running initial research...")
        st = research.run_research(cid)
        print("   Research stats:", st)

    # 2. Adaptive 10-question interview
    ist = interview.status(cid)
    if not ist["complete"]:
        print("2) Running adaptive 10-question interview...")
        skipped_one = False
        while True:
            qa = interview.next_question(cid)
            if qa is None:
                break
            print(f"   Q{qa.q_no} [{qa.theme}]{' (followup)' if qa.is_followup else ''}: {qa.question}")
            # Demonstrate skipping 1 confidential question on MeetUniversity (e.g., Q8 or revenue)
            if not skipped_one and qa.q_no == 9 and not qa.is_followup:
                interview.skip(qa.id)
                skipped_one = True
                print("   -> [Skipped as confidential]")
            else:
                ans = answer_as_founder(name, cfg["persona"], qa.question)
                interview.answer(qa.id, ans)
                print(f"   -> {ans[:140]}...")
        n_facts = interview.build_structured_profile(cid)
        print(f"   Built structured profile: {n_facts} founder facts.")

    # 3. Build Signal Stack
    s = get_session()
    n_src = s.query(Source).filter(Source.company_id == cid).count()
    s.close()
    if n_src < 5:
        print("3) Building Signal Stack (competitors + source discovery + validation)...")
        st = discovery.build_signal_stack(cid)
        print("   Stack stats:", st)
        n_appr = discovery.approve_recommended(cid)
        print(f"   Approved recommended sources: {n_appr}")

    # Ensure MeetUniversity reaches >= 20 approved valid sources (approving additional ok pending sources if needed)
    s = get_session()
    appr = s.query(Source).filter(Source.company_id == cid, Source.status == "approved").count()
    target = cfg.get("min_sources", 12)
    if appr < target:
        pend = (
            s.query(Source)
            .filter(Source.company_id == cid, Source.status == "pending")
            .order_by(Source.specificity.desc(), Source.credibility.desc())
            .all()
        )
        for src in pend:
            if appr >= target:
                break
            if src.validation.get("ok"):
                src.status = "approved"
                appr += 1
        s.commit()
    n_comp = s.query(Competitor).filter(Competitor.company_id == cid).count()
    print(f"   Approved sources: {appr} | Verified competitors: {n_comp}")
    s.close()

    # Optional internal CSV upload (clearly labeled synthetic demo data)
    if cfg.get("internal_csv") and cfg["internal_csv"].exists():
        s = get_session()
        has_int = s.query(RawItem).filter(RawItem.company_id == cid, RawItem.category == "internal").count()
        s.close()
        if not has_int:
            print("4) Ingesting labeled synthetic internal CSV...")
            doc = internal.ingest(cid, cfg["internal_csv"].name, cfg["internal_csv"].read_bytes(), label=cfg["internal_label"])
            print(f"   Ingested {doc.filename} ({len(doc.text)} chars)")

    # 5. Weekly pipeline (crawl -> analyse -> rank -> Monday Brief)
    print("5) Running full weekly intelligence pipeline (crawl -> analyse -> rank -> brief)...")
    res = jobs.run_weekly(cid, trigger="scheduled", days=30)
    print("   Weekly pipeline result:", {k: v for k, v in res.items() if k != "error"}, "| err:", (res.get("error") or "")[:200])

    # 6. Monthly audit (MeetUniversity)
    if cfg.get("run_audit"):
        print("6) Running monthly source-health audit...")
        aud = jobs.run_monthly(cid, trigger="scheduled")
        print("   Audit result:", {k: v for k, v in aud.items() if k != "report"})

    # 7. Context change reassessment (MeetUniversity)
    if cfg.get("context_change"):
        print("7) Running business context-change reassessment...")
        cc = discovery.reassess_after_context_change(cid, cfg["context_change"])
        print("   Context change stats:", {k: v for k, v in cc.items() if k != "report"})

    s = get_session()
    tot_rec = s.query(RawItem).filter(RawItem.company_id == cid).count()
    tot_sig = s.query(Signal).filter(Signal.company_id == cid, Signal.material == True).count()  # noqa
    s.close()
    print(f"DONE {name}: records={tot_rec}, material_signals={tot_sig}")
    return cid


def main():
    init_db()
    for cfg in COMPANIES:
        run_company(cfg)
    print("\nExporting 3 sample briefs and docs/TEST_EVIDENCE.md...")
    from scripts import export_evidence

    export_evidence.main()
    print("\nLLM usage summary:", llm.USAGE)


if __name__ == "__main__":
    main()
