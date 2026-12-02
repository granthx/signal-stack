"""Initial company research -> profile with verified facts vs assumptions."""
from __future__ import annotations

import re

from core import llm, web
from db.models import Company, InterviewQA, JobRun, ProfileFact, get_session, utcnow

KEY_PAGE_HINTS = [
    "about", "service", "product", "pricing", "price", "plan", "course", "program", "solution",
    "feature", "how-it-works", "why", "customer", "partner", "career", "team", "faq", "blog", "news", "press",
]

PROFILE_FIELDS = [
    "summary", "industry", "offerings", "revenue_streams", "customer_segments", "geography",
    "positioning", "business_model", "differentiators", "customer_problems", "public_competitor_mentions",
    "recent_public_news", "search_keywords",
]


def _clip(s: str, n: int) -> str:
    s = re.sub(r"\s+", " ", s or "").strip()
    return s[:n]


def crawl_company_site(url: str, max_pages: int = 8) -> list[dict]:
    pages = []
    try:
        r = web.fetch(url)
        r.raise_for_status()
    except Exception as e:
        return [{"url": url, "title": "", "text": "", "error": str(e)}]
    home = web.extract(r.text, str(r.url))
    pages.append({"url": str(r.url), "title": home["title"], "text": _clip(home["text"], 4000)})
    links = web.page_links(r.text, str(r.url))
    scored = []
    for u, t in links:
        key = (u + " " + t).lower()
        s = sum(1 for h in KEY_PAGE_HINTS if h in key)
        if s and not re.search(r"\.(pdf|jpg|png|zip)$|login|signin|signup|cart|wp-admin", u.lower()):
            scored.append((s, len(u), u))
    scored.sort(key=lambda x: (-x[0], x[1]))
    for _, _, u in scored[: max_pages * 2]:
        if len(pages) >= max_pages:
            break
        try:
            rr = web.fetch(u)
            if rr.status_code != 200 or "html" not in rr.headers.get("content-type", ""):
                continue
            ex = web.extract(rr.text, u)
            if len(ex["text"]) > 200:
                pages.append({"url": u, "title": ex["title"], "text": _clip(ex["text"], 2500)})
        except Exception:
            continue
    return pages


def public_search(name: str, url: str) -> list[dict]:
    dom = web.domain(url)
    queries = [
        f'"{name}" {dom}',
        f'"{name}" reviews',
        f'"{name}" funding OR acquisition OR launch',
        f'"{name}" alternatives competitors',
    ]
    results, seen = [], set()
    for q in queries:
        for r in web.web_search(q, max_results=6):
            n = web.normalize_url(r["url"])
            if n in seen:
                continue
            seen.add(n)
            results.append({**r, "query": q})
    for r in web.news_search(f'"{name}"', max_results=8):
        n = web.normalize_url(r["url"])
        if n not in seen:
            seen.add(n)
            results.append({**r, "query": "news", "published": str(r.get("published") or "")})
    return results


PROFILE_PROMPT = """You are building an initial company intelligence profile for "{name}" ({url}).

Below is evidence collected from the company's own website and public web/news search results.
Each evidence block has an ID and URL.

{evidence}

Build a profile. RULES:
- A fact is "verified" ONLY if it is directly stated in the evidence; cite the exact evidence URL in source_url.
- Anything inferred, generalised or guessed MUST have status "assumption" (source_url may be empty or the URL it was inferred from).
- Do not invent numbers, customers, funding or competitors that are not in the evidence. If unknown, say it is unknown as an assumption.
- Use these fields (multiple facts per field allowed): {fields}
- "search_keywords": 6-10 short phrases describing the PROBLEM SPACE customers search for (not the brand), useful to find customer discussions and market news.
- "customer_problems": the problems the company solves, phrased from the customer's perspective.

Return JSON:
{{"facts": [{{"field": "...", "value": "...", "status": "verified|assumption", "source_url": "..."}}],
  "one_line": "one sentence description",
  "industry": "short industry label",
  "geography": "primary markets",
  "research_gaps": ["what could not be verified and should be asked in the interview"]}}
"""


def run_research(company_id: int) -> dict:
    s = get_session()
    company = s.get(Company, company_id)
    run = JobRun(company_id=company_id, job_type="research")
    s.add(run)
    s.commit()
    try:
        pages = crawl_company_site(company.url)
        results = public_search(company.name, company.url)
        blocks, allowed_urls = [], set()
        for i, p in enumerate(pages):
            if p.get("text"):
                blocks.append(f"[SITE-{i}] {p['url']}\nTitle: {p['title']}\n{p['text']}")
                allowed_urls.add(p["url"])
        for i, r in enumerate(results[:30]):
            blocks.append(f"[WEB-{i}] {r['url']}\nTitle: {r['title']}\nSnippet: {_clip(r['snippet'], 400)}")
            allowed_urls.add(r["url"])
        evidence = "\n\n".join(blocks)[:45000]
        data = llm.complete(
            PROFILE_PROMPT.format(name=company.name, url=company.url, evidence=evidence, fields=", ".join(PROFILE_FIELDS)),
            temperature=0.2,
        )
        if isinstance(data, list):
            data = {"facts": data}
        elif not isinstance(data, dict):
            data = {}
        allowed_norm = {web.normalize_url(u) for u in allowed_urls}
        # replace previous AI facts; keep founder-provided facts
        s.query(ProfileFact).filter(ProfileFact.company_id == company_id, ProfileFact.status != "founder").delete()
        n_ver = n_ass = 0
        for f in data.get("facts", []):
            if not isinstance(f, dict):
                continue
            status = f.get("status", "assumption")
            src = f.get("source_url", "") or ""
            # guard: a "verified" fact must cite a URL we actually fetched
            if status == "verified" and web.normalize_url(src) not in allowed_norm:
                status = "assumption"
            if status not in ("verified", "assumption"):
                status = "assumption"
            n_ver += status == "verified"
            n_ass += status == "assumption"
            s.add(ProfileFact(company_id=company_id, field=f.get("field", "other")[:80], value=str(f.get("value", "")), status=status, source_url=src))
        company.research = {
            "one_line": data.get("one_line", ""),
            "industry": data.get("industry", ""),
            "geography": data.get("geography", ""),
            "research_gaps": data.get("research_gaps", []),
            "pages": [{"url": p["url"], "title": p.get("title", ""), "error": p.get("error", "")} for p in pages],
            "search_results": [{"title": r["title"], "url": r["url"], "snippet": _clip(r["snippet"], 300), "query": r.get("query", "")} for r in results],
            "researched_at": utcnow().isoformat(),
        }
        if company.stage == "created":
            company.stage = "researched"
        run.status = "success"
        run.stats = {"pages": len(pages), "search_results": len(results), "verified": n_ver, "assumptions": n_ass}
    except Exception as e:
        run.status = "failed"
        run.error = str(e)
        raise
    finally:
        run.finished_at = utcnow()
        s.commit()
        s.close()
    return dict(run.stats)


def profile_text(company_id: int, include_assumptions: bool = True) -> str:
    """Compact text representation of the company intelligence profile, used in prompts."""
    s = get_session()
    c = s.get(Company, company_id)
    facts = s.query(ProfileFact).filter(ProfileFact.company_id == company_id).all()
    qas = s.query(InterviewQA).filter(InterviewQA.company_id == company_id, InterviewQA.answered == True).order_by(InterviewQA.q_no).all()  # noqa
    s.close()
    lines = [f"Company: {c.name} ({c.url})", f"Description: {c.research.get('one_line', '')}",
             f"Industry: {c.research.get('industry', '')}", f"Geography: {c.research.get('geography', '')}"]
    by_field: dict[str, list[str]] = {}
    for f in facts:
        if f.status == "assumption" and not include_assumptions:
            continue
        tag = {"verified": "V", "assumption": "A", "founder": "F"}[f.status]
        by_field.setdefault(f.field, []).append(f"[{tag}] {f.value}")
    for k, vs in by_field.items():
        lines.append(f"{k}: " + " | ".join(vs[:6]))
    if qas:
        lines.append("\nFounder interview:")
        for q in qas:
            lines.append(f"Q{q.q_no} ({q.theme}): {q.question}\nA: {'[skipped - confidential]' if q.skipped else q.answer}")
    lines.append("\n(V=verified public fact, A=AI assumption, F=founder-provided)")
    return "\n".join(lines)
