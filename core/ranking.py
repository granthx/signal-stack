"""Signal ranking. Keeps SEPARATE measures for source reliability, evidence strength and strategic relevance.

score (0-100) = 100 * (0.25*relevance + 0.20*impact + 0.15*urgency + 0.15*credibility + 0.10*recency + 0.15*novelty)
where relevance/impact/urgency are normalised from 1-5 to 0-1, and credibility = source_reliability * evidence_strength.
An AI confidence score is never used as proof that an event happened: evidence strength comes from the source type,
whether the quoted evidence was found verbatim in the collected text, and corroboration by independent sources.
"""
from __future__ import annotations

import math
from datetime import timedelta

from rapidfuzz import fuzz

from core import web
from db.models import RawItem, Signal, Source, utcnow

W = {"relevance": 0.25, "impact": 0.20, "urgency": 0.15, "credibility": 0.15, "recency": 0.10, "novelty": 0.15}

EVIDENCE_BASE = {
    "primary_official": 1.0, "primary_company": 0.9, "primary_publisher": 0.8, "reported_media": 0.7,
    "user_provided": 0.8, "community_single_source": 0.4, "unverified": 0.3,
}


def _n(v: float) -> float:
    return (max(1.0, min(5.0, v or 1)) - 1) / 4


def rank_company(company_id: int, s) -> None:
    sigs = s.query(Signal).filter(Signal.company_id == company_id).order_by(Signal.created_at).all()
    items = {i.id: i for i in s.query(RawItem).filter(RawItem.company_id == company_id).all()}
    sources = {x.id: x for x in s.query(Source).filter(Source.company_id == company_id).all()}
    now = utcnow()
    seen: list[Signal] = []
    for sg in sigs:
        it = items.get(sg.item_id)
        src = sources.get(it.source_id) if it else None
        # 1) source reliability: from the source's validated credibility
        sg.source_reliability = round(src.credibility if src else 0.5, 2)
        # 2) evidence strength: verification class + verbatim quote check + corroboration
        ev = EVIDENCE_BASE.get(sg.verification_status, 0.5)
        if not sg.evidence_verified:
            ev *= 0.8
        corroborating = set()
        for other in sigs:
            if other.id == sg.id or not other.material:
                continue
            oit = items.get(other.item_id)
            if not oit or not it or web.domain(oit.url) == web.domain(it.url):
                continue
            if abs(((other.happened_at or now) - (sg.happened_at or now)).days) <= 14 and fuzz.token_set_ratio(other.what_happened, sg.what_happened) >= 72:
                corroborating.add(web.domain(oit.url))
        ev = min(1.0, ev + 0.1 * len(corroborating))
        sg.evidence_strength = round(ev, 2)
        # 3) recency — do NOT treat undated items as "0 days old"
        event_date = sg.happened_at or (it.published_at if it else None)
        if event_date is not None:
            days = max(0, (now - event_date).days)
            sg.recency = round(math.exp(-days / 14), 2)
        else:
            days = None
            sg.recency = 0.25  # conservative recency for undated community/search items
        # 4) novelty vs. earlier signals (60 days) — smooth continuous ramp above 40% similarity
        best = 0
        for prev in seen:
            if (sg.created_at - prev.created_at) > timedelta(days=60):
                continue
            best = max(best, fuzz.token_set_ratio(prev.what_happened, sg.what_happened))
        sg.novelty = 1.0 if best <= 40 else max(0.0, round(1.0 - (best - 40) / 60.0, 2))
        seen.append(sg)
        cred = sg.source_reliability * sg.evidence_strength
        score = (
            W["relevance"] * _n(sg.relevance) + W["impact"] * _n(sg.impact) + W["urgency"] * _n(sg.urgency)
            + W["credibility"] * cred + W["recency"] * sg.recency + W["novelty"] * sg.novelty
        )
        if not sg.material:
            score *= 0.4
        sg.score = round(100 * score, 1)
        reasons = []
        if sg.relevance >= 4:
            reasons.append(f"high strategic relevance ({sg.relevance:.0f}/5)")
        if sg.impact >= 4:
            reasons.append(f"high business impact ({sg.impact:.0f}/5) on {sg.business_area or 'the business'}")
        if sg.urgency >= 4:
            reasons.append(f"urgent ({sg.urgency:.0f}/5)")
        reasons.append(f"source reliability {sg.source_reliability:.2f}, evidence {sg.verification_status.replace('_', ' ')} ({sg.evidence_strength:.2f})")
        if corroborating:
            reasons.append(f"corroborated by {len(corroborating)} other source(s): {', '.join(sorted(corroborating))[:120]}")
        if event_date is not None:
            reasons.append(f"{days} day(s) old")
        else:
            disc = it.discovered_at.strftime("%Y-%m-%d") if it and it.discovered_at else "unknown"
            reasons.append(f"publication date unknown (discovered {disc}, recency capped at 0.25)")
        if sg.novelty < 0.5:
            reasons.append("similar to an earlier signal (low novelty)")
        if not sg.material:
            reasons.append("judged not material (general news)")
        sg.why_ranked = "; ".join(reasons)
    s.commit()
