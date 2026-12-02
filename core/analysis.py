"""Intelligence analysis engine: turns collected items into evidence-backed, business-specific signals."""
from __future__ import annotations

import re

from rapidfuzz import fuzz

from core import llm, web
from core.ranking import rank_company
from core.research import profile_text
from db.models import JobRun, RawItem, Signal, Source, get_session, utcnow

BATCH = 8

ANALYSIS_PROMPT = """You are the intelligence analyst for {name}. Analyse the newly collected items below.

COMPANY CONTEXT:
{profile}

COMPETITORS: {competitors}

ITEMS:
{items}

For each item decide whether it is a MATERIAL development for {name} (would change a decision, priority, message, price,
product, channel, risk or opportunity). General news with no clear link to this business is NOT material (material=false).
For customer items, focus on customer PROBLEMS, complaints, questions, unmet needs, alternatives considered, sentiment.
For internal items, focus on objections, lost-deal reasons, product requests, sales patterns, operational risks.

STRICT EVIDENCE RULES:
- "what_happened" must only state what the item text says. Do not add facts that are not in the text.
- "evidence_quote" MUST be copied VERBATIM (character-for-character, exact numbers & negations) from the item text (one or two sentences, max 300 chars).
- "why_it_matters" is YOUR interpretation: specific to {name}'s segments/products/markets — never generic advice.
- "customer_language": verbatim customer phrase if the item contains one, else "".
- "sentiment": for customer/review/internal items, one of "positive", "neutral", "negative", "mixed", "unknown" tied to the quoted evidence; else "neutral" or "unknown".
- "alternatives_considered": comma-separated alternative products, countries, or substitutes explicitly named in the item text (else "").

Return JSON: {{"signals": [{{"item_id": <id>, "material": true|false, "what_happened": "...", "when": "YYYY-MM-DD or unknown",
"competitor": "competitor name or empty", "evidence_quote": "...", "why_it_matters": "...",
"business_area": "e.g. pricing / product / acquisition channel / regulation / partnerships / customer experience",
"signal_type": "opportunity|threat|neutral", "sentiment": "positive|neutral|negative|mixed|unknown",
"alternatives_considered": "", "relevance": 1-5, "impact": 1-5, "urgency": 1-5,
"suggested_action": "concrete thing {name} should consider this week (specific, not generic)", "customer_language": ""}}]}}
Return exactly one entry per item (material=false entries may have short fields)."""


def _norm(s: str) -> str:
    return re.sub(r"[^a-z0-9 ]", "", re.sub(r"\s+", " ", (s or "").lower())).strip()


def quote_in_text(quote: str, text: str) -> bool:
    """Strict verbatim check after punctuation/whitespace normalization.

    Exact substring match prevents silent acceptance of altered numbers (e.g. 29% vs 92%) or negations ('not').
    """
    q, t = _norm(quote), _norm(text)
    if not q or len(q) < 15:
        return False
    return q in t


def verification_status(src: Source, item: RawItem) -> str:
    if src.category == "internal":
        return "user_provided"
    if src.type in ("web_search", "hn_query"):
        return "community_single_source"
    d = web.domain(item.url)
    if d == "gov.uk" or any(d.endswith(t) for t in (".gov", ".gov.uk", ".gov.in", ".nic.in", ".gc.ca", ".gov.au", ".europa.eu", ".edu")):
        return "primary_official"
    if src.type in ("rss", "html") and src.competitor_name:
        return "primary_company"
    if src.type in ("rss", "html"):
        return "primary_publisher"
    return "reported_media"


def analyze_company(company_id: int, max_items: int = 80, trigger: str = "manual", progress=None) -> dict:
    s = get_session()
    run = JobRun(company_id=company_id, job_type="analysis", trigger=trigger)
    s.add(run)
    s.commit()
    stats = {"items": 0, "signals": 0, "material": 0, "quote_mismatch": 0, "batches_failed": 0}
    try:
        from db.models import Company, Competitor

        company = s.get(Company, company_id)
        comps = [c.name for c in s.query(Competitor).filter(Competitor.company_id == company_id).all()]
        items = (
            s.query(RawItem)
            .filter(RawItem.company_id == company_id, RawItem.analyzed == False, RawItem.duplicate_of == None)  # noqa
            .order_by(RawItem.published_at.desc().nullslast(), RawItem.discovered_at.desc())
            .limit(max_items)
            .all()
        )
        sources = {x.id: x for x in s.query(Source).filter(Source.company_id == company_id).all()}
        prof = profile_text(company_id)[:6000]
        stats["items"] = len(items)
        for b in range(0, len(items), BATCH):
            batch = items[b : b + BATCH]
            if progress:
                progress(b / max(len(items), 1), f"Analysing items {b + 1}-{b + len(batch)} of {len(items)}")
            blocks = []
            for it in batch:
                src = sources.get(it.source_id)
                blocks.append(
                    f"--- ITEM {it.id} | category={it.category} | source={src.name if src else ''} | url={it.url}\n"
                    f"published={it.published_at.date() if it.published_at else 'unknown'} | title={it.title}\n{it.text[:1800]}"
                )
            try:
                data = llm.complete(
                    ANALYSIS_PROMPT.format(name=company.name, profile=prof, competitors=", ".join(comps) or "(none)", items="\n\n".join(blocks)),
                    temperature=0.2,
                )
            except Exception as e:
                stats["batches_failed"] += 1
                run.error = (run.error + f"\nbatch {b}: {e}")[:2000]
                continue
            by_id = {it.id: it for it in batch}
            sig_list = data if isinstance(data, list) else (data.get("signals", []) if isinstance(data, dict) else [])
            for sg in sig_list:
                if not isinstance(sg, dict):
                    continue
                try:
                    iid = int(sg.get("item_id"))
                except Exception:
                    continue
                it = by_id.get(iid)
                if not it:
                    continue  # guard: the model referenced an item we did not give it
                src = sources.get(it.source_id)
                quote = (sg.get("evidence_quote") or "").strip()
                matched = quote_in_text(quote, it.text)
                if not matched:
                    stats["quote_mismatch"] += 1
                    quote = it.snippet[:300]  # fall back to real collected text, never the model's paraphrase
                cl = sg.get("customer_language", "") or ""
                if cl and not quote_in_text(cl, it.text):
                    cl = ""
                happened = web.parse_date(sg.get("when")) if sg.get("when") not in (None, "", "unknown") else None
                # never let the model move dates outside what the source says
                happened = it.published_at or happened
                sent = str(sg.get("sentiment") or "unknown").lower().strip()
                if sent not in ("positive", "neutral", "negative", "mixed", "unknown"):
                    sent = "unknown"
                alts = str(sg.get("alternatives_considered") or "").strip()[:400]
                sig = Signal(
                    company_id=company_id, item_id=it.id, category=it.category, competitor_name=(sg.get("competitor") or src.competitor_name or "")[:200],
                    what_happened=sg.get("what_happened", it.title)[:2000], happened_at=happened, evidence_quote=quote,
                    evidence_verified=matched, verification_status=verification_status(src, it), why_it_matters=sg.get("why_it_matters", ""),
                    business_area=(sg.get("business_area") or "")[:120], signal_type=sg.get("signal_type", "neutral") if sg.get("signal_type") in ("opportunity", "threat", "neutral") else "neutral",
                    suggested_action=sg.get("suggested_action", ""), customer_language=cl, sentiment=sent, alternatives_considered=alts,
                    relevance=_clamp(sg.get("relevance")), impact=_clamp(sg.get("impact")), urgency=_clamp(sg.get("urgency")),
                    material=bool(sg.get("material")),
                )
                s.add(sig)
                stats["signals"] += 1
                stats["material"] += sig.material
            for it in batch:
                it.analyzed = True
            s.commit()
        rank_company(company_id, s)
        run.stats = stats
        run.status = "success" if stats["batches_failed"] == 0 else ("partial" if stats["signals"] else "failed")
    except Exception as e:
        run.status = "failed"
        run.error = (run.error + f"\n{type(e).__name__}: {e}").strip()[:2000]
        raise
    finally:
        run.stats = stats
        run.finished_at = utcnow()
        s.commit()
        s.close()
    return stats


def _clamp(v, lo=1.0, hi=5.0) -> float:
    try:
        return max(lo, min(hi, float(v)))
    except Exception:
        return lo
