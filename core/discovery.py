"""Intelligent source discovery: competitors (search-grounded + verified) and Signal Stack sources with justification."""
from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor

from core import llm, validator, web
from core.research import profile_text
from db.models import Audit, Company, Competitor, JobRun, Source, get_session, utcnow

COMP_PROMPT = """Identify the most relevant competitors and substitutes for this company.

COMPANY PROFILE:
{profile}

WEB SEARCH EVIDENCE (use it to ground your choices; prefer companies that appear here):
{evidence}

Return 8-12 candidates. Include direct competitors AND substitutes (other ways customers solve the same problem).
Only include REAL organisations that operate in the same market/geography. Do not include the company itself.
For each, explain specifically why it matters to THIS company (overlapping segment, product, geography, channel).

Return JSON: {{"competitors": [{{"name": "...", "website": "https://...", "kind": "direct|substitute",
"description": "what they do (1 sentence)", "why_relevant": "...", "evidence_url": "URL from the evidence above if any, else empty",
"disambiguation_keyword": "a word to add to news searches if the name is ambiguous, else empty"}}]}}"""

SOURCE_PROMPT = """Design the external Signal Stack for this company: the specific sources an intelligence analyst should monitor.

COMPANY PROFILE:
{profile}

COMPETITORS ALREADY TRACKED (competitor sources are created separately, do NOT list them): {competitors}
{extra}
Propose sources in two categories:

A) "customers" (6-9 sources): where the company's CUSTOMERS discuss the PROBLEMS the company solves (not just brand mentions):
   - type "web_search": a search query restricted to a community/review site, e.g. 'site:reddit.com <problem phrase>' or 'site:quora.com <problem>'
     or a review site for the company/competitors (e.g. 'site:trustpilot.com <company>'). Use customers' own language.
   - type "news_query": a news query about customer problems/expectations (not brand names)
   - type "hn_query": only if customers are developers/tech buyers
   - type "site": a specific public forum/review page URL that is likely crawlable
B) "market" (8-12 sources): regulatory, policy, industry, economic and technology developments that could MATERIALLY affect this business:
   - type "site": official regulator/government newsroom or industry publication homepage/news page (we auto-detect RSS). Give exact URLs.
   - type "news_query": a focused news query for a specific regulatory/market topic (e.g. '<country> student visa rule change')

Rules: each source must be SPECIFIC to this company's problem space, RECENT (regularly updated) and CREDIBLE.
Queries should be short (2-6 words, max 1 quoted phrase). Every source needs a concrete reason tied to this company.

Return JSON: {{"sources": [{{"category": "customers|market", "type": "web_search|news_query|hn_query|site",
"name": "short display name", "url": "for type site only", "query": "for query types only",
"reason": "why monitoring this helps THIS company make decisions", "specificity": 0.0-1.0, "credibility": 0.0-1.0}}]}}"""


def _competitor_evidence(company: Company) -> str:
    kw = company.research.get("industry", "")
    geo = company.research.get("geography", "")
    queries = [f'"{company.name}" alternatives', f'"{company.name}" vs', f"top {kw} companies {geo}".strip(), f"best {kw} {geo}".strip()]
    lines, seen = [], set()
    for q in queries:
        for r in web.web_search(q, max_results=8):
            n = web.normalize_url(r["url"])
            if n in seen:
                continue
            seen.add(n)
            lines.append(f"- {r['title']} | {r['url']} | {r['snippet'][:250]}")
    for r in company.research.get("search_results", []):
        if "alternative" in r.get("query", "") or "competitor" in r.get("query", ""):
            lines.append(f"- {r['title']} | {r['url']} | {r['snippet'][:250]}")
    return "\n".join(lines[:45])


NON_OFFICIAL_DOMAINS = ("wikipedia.org", "linkedin.com", "crunchbase.com", "g2.com", "capterra.com", "trustpilot.com",
                        "reddit.com", "youtube.com", "facebook.com", "instagram.com", "x.com", "twitter.com")


def _verify_competitor(c: dict) -> dict:
    """Verify the organisation exists: its website must load. Falls back to a search for the official site."""
    site = (c.get("website") or "").strip()
    if site and not site.startswith("http"):
        site = "https://" + site
    c["verified"] = False
    if site:
        try:
            r = web.fetch(site, timeout=15)
            if r.status_code < 400:
                c["website"], c["verified"] = str(r.url), True
        except Exception:
            pass
    if not c["verified"]:
        import re as _re
        tokens = [w.lower() for w in _re.findall(r"[A-Za-z0-9]+", c.get("name", "")) if len(w) >= 3 and w.lower() not in {"the", "inc", "ltd", "pvt", "llc", "corp", "and"}]
        tok = tokens[0] if tokens else ""
        res = web.web_search(f'{c.get("name", "")} official site', max_results=5) if tok else []
        for r in res:
            if any(nd in web.domain(r["url"]) for nd in NON_OFFICIAL_DOMAINS):
                continue
            if tok and tok in (r["url"] + " " + r["title"]).lower():
                c["website"], c["verified"] = r["url"], True
                c["evidence_url"] = c.get("evidence_url") or r["url"]
                break
    return c


def discover_competitors(company_id: int, s=None) -> list[Competitor]:
    own = s is None
    s = s or get_session()
    company = s.get(Company, company_id)
    data = llm.complete(
        COMP_PROMPT.format(profile=profile_text(company_id)[:9000], evidence=_competitor_evidence(company)), temperature=0.2
    )
    comp_list = data if isinstance(data, list) else (data.get("competitors", []) if isinstance(data, dict) else [])
    cands = [c for c in comp_list if isinstance(c, dict) and c.get("name") and web.domain(c.get("website", "")) != web.domain(company.url)]
    with ThreadPoolExecutor(max_workers=4) as ex:
        cands = list(ex.map(_verify_competitor, cands))
    verified = [c for c in cands if c["verified"]][:10]
    s.query(Competitor).filter(Competitor.company_id == company_id).delete()
    rows = []
    for c in verified:
        row = Competitor(
            company_id=company_id, name=c["name"], url=c.get("website", ""), kind=c.get("kind", "direct"),
            description=c.get("description", ""), why_relevant=c.get("why_relevant", ""), evidence_url=c.get("evidence_url", ""), verified=True,
        )
        row._disamb = c.get("disambiguation_keyword", "")  # transient
        s.add(row)
        rows.append(row)
    s.commit()
    if own:
        s.close()
    return rows


def _competitor_source_candidates(comp: Competitor, disamb: str = "", include_extras: bool = False) -> list[dict]:
    q = f'"{comp.name}"' + (f" {disamb}" if disamb else "")
    out = [
        {
            "category": "competitors", "type": "news_query", "query": q, "name": f"{comp.name} — news",
            "competitor_name": comp.name, "specificity": 0.8, "credibility": 0.7,
            "reason": f"Tracks launches, pricing, partnerships, funding and expansion news for {comp.name}. {comp.why_relevant}",
        }
    ]
    if comp.url:
        # try to find blog/news, pricing, and careers pages on the competitor site
        page, pricing_url, careers_url = comp.url, "", ""
        try:
            r = web.fetch(comp.url, timeout=15)
            links = web.page_links(r.text, str(r.url))
            for u, t in links:
                k = (u + " " + t).lower()
                if page == comp.url and any(h in k for h in ("/blog", "/news", "/press", "newsroom", "/updates", "/media")):
                    page = u
                elif not pricing_url and any(h in k for h in ("/pricing", "/plans", "/fees", "/charges", "pricing")):
                    pricing_url = u
                elif not careers_url and any(h in k for h in ("/careers", "/jobs", "we-are-hiring", "join-us")):
                    careers_url = u
        except Exception:
            pass
        out.append(
            {
                "category": "competitors", "type": "site", "url": page, "name": f"{comp.name} — website/blog",
                "competitor_name": comp.name, "specificity": 0.75, "credibility": 0.7,
                "reason": f"Primary source for {comp.name}'s own announcements, offerings and positioning changes.",
            }
        )
        if include_extras and pricing_url:
            out.append(
                {
                    "category": "competitors", "type": "site", "url": pricing_url, "name": f"{comp.name} — pricing/plans",
                    "competitor_name": comp.name, "specificity": 0.85, "credibility": 0.8,
                    "reason": f"Monitors public pricing, fees, and package changes for {comp.name}.",
                }
            )
        if include_extras and careers_url:
            out.append(
                {
                    "category": "competitors", "type": "site", "url": careers_url, "name": f"{comp.name} — careers/hiring",
                    "competitor_name": comp.name, "specificity": 0.7, "credibility": 0.75,
                    "reason": f"Tracks hiring signals, new markets, and technology adoption at {comp.name}.",
                }
            )
    if include_extras:
        out.append(
            {
                "category": "competitors", "type": "web_search", "query": f'"{comp.name}" reviews OR complaints',
                "name": f"{comp.name} — customer reviews & complaints", "competitor_name": comp.name,
                "specificity": 0.75, "credibility": 0.55,
                "reason": f"Tracks public customer reviews, service complaints, and switching friction for {comp.name}.",
            }
        )
    return out


def _save_sources(s, company_id: int, cands: list[dict], discovered_by: str = "ai") -> list[Source]:
    existing = {web.normalize_url(x.url) for x in s.query(Source).filter(Source.company_id == company_id).all()}
    rows = []
    for c in cands:
        url = c.get("url", "")
        if not url or web.normalize_url(url) in existing:
            continue
        existing.add(web.normalize_url(url))
        v = c.get("validation", {})
        status = "pending"
        if not v.get("ok"):
            status = "rejected" if v.get("robots_ok") is False else "pending"
        row = Source(
            company_id=company_id, category=c["category"], type=c["type"], name=validator.clean_name(c.get("name", url)), url=url,
            reason=c.get("reason", ""), competitor_name=c.get("competitor_name", ""), specificity=c.get("specificity", 0.5),
            recency=c.get("recency", 0.5), credibility=c.get("credibility", 0.5), status=status, discovered_by=discovered_by,
            validation={**v, "recommended": c.get("recommended", False)},
        )
        s.add(row)
        rows.append(row)
    s.commit()
    return rows


def _ensure_internal_source(s, company_id: int):
    if not s.query(Source).filter(Source.company_id == company_id, Source.category == "internal").first():
        s.add(Source(company_id=company_id, category="internal", type="upload", name="Internal uploads (CRM, transcripts, feedback)",
                     url=f"internal://company/{company_id}", reason="Founder-provided internal data: CRM exports, sales/support transcripts, "
                     "feedback and reports. Reveals objections, lost-deal reasons and product requests not visible externally.",
                     specificity=1.0, credibility=0.9, recency=1.0, status="approved", discovered_by="user"))
        s.commit()


def propose_sources(company_id: int, extra: str = "") -> list[dict]:
    s = get_session()
    comps = s.query(Competitor).filter(Competitor.company_id == company_id, Competitor.status == "active").all()
    s.close()
    data = llm.complete(
        SOURCE_PROMPT.format(profile=profile_text(company_id)[:9000], competitors=", ".join(c.name for c in comps) or "(none)", extra=extra),
        temperature=0.3,
    )
    src_list = data if isinstance(data, list) else (data.get("sources", []) if isinstance(data, dict) else [])
    return [c for c in src_list if isinstance(c, dict) and c.get("category") in ("customers", "market") and (c.get("url") or c.get("query"))]


def build_signal_stack(company_id: int, trigger: str = "manual") -> dict:
    s = get_session()
    run = JobRun(company_id=company_id, job_type="build_signal_stack", trigger=trigger)
    s.add(run)
    s.commit()
    try:
        comps = discover_competitors(company_id, s)
        cands = []
        for idx, c in enumerate(comps):
            cands += _competitor_source_candidates(c, getattr(c, "_disamb", ""), include_extras=(idx < 3))
        cands += propose_sources(company_id)
        with ThreadPoolExecutor(max_workers=6) as ex:
            cands = list(ex.map(validator.validate, cands))
        rows = _save_sources(s, company_id, cands)
        _ensure_internal_source(s, company_id)
        company = s.get(Company, company_id)
        if company.stage in ("created", "researched", "interviewed"):
            company.stage = "stacked"
        run.status = "success"
        run.stats = {"competitors": len(comps), "sources_created": len(rows), "recommended": sum(1 for r in rows if r.validation.get("recommended"))}
    except Exception as e:
        run.status, run.error = "failed", str(e)
        raise
    finally:
        run.finished_at = utcnow()
        s.commit()
        s.close()
    return run.stats


def approve_recommended(company_id: int) -> int:
    s = get_session()
    n = 0
    for src in s.query(Source).filter(Source.company_id == company_id, Source.status == "pending").all():
        if src.validation.get("recommended"):
            src.status = "approved"
            n += 1
    s.commit()
    s.close()
    return n


def add_manual_source(company_id: int, category: str, kind: str, value: str, name: str, reason: str) -> Source | None:
    cand = {"category": category, "type": kind, "name": name or value, "reason": reason or "Added manually by founder", "specificity": 0.8, "credibility": 0.7}
    if kind in ("news_query", "web_search", "hn_query"):
        cand["query"] = value
    else:
        cand["url"] = value
        cand["type"] = "site"
    cand = validator.validate(cand)
    s = get_session()
    rows = _save_sources(s, company_id, [cand], discovered_by="user")
    for r in rows:
        r.status = "approved" if cand["validation"].get("ok") else "pending"
    s.commit()
    s.close()
    return rows[0] if rows else None


# ----------------------------------------------------------------------------- context change
REASSESS_PROMPT = """The company's business context has changed. Reassess its Signal Stack AND its competitor list.

WHAT CHANGED (founder note): {change}

UPDATED COMPANY PROFILE:
{profile}

CURRENT ACTIVE COMPETITORS:
{competitors}

CURRENT ACTIVE SOURCES:
{sources}

1) For EACH competitor decide keep or remove under the new context, and optionally propose 1-4 NEW competitors/substitutes that become relevant under the new focus (real organisations with official websites).
2) For EACH source decide keep or remove under the new context, with a specific reason. Remove sources that are no longer relevant to the new focus.
3) List gaps: what new topics/sources the stack now needs.

Return JSON: {{"competitor_decisions": [{{"id": <comp id>, "decision": "keep|remove", "reason": "..."}}],
"new_competitors": [{{"name": "...", "website": "https://...", "kind": "direct|substitute", "description": "...", "why_relevant": "..."}}],
"decisions": [{{"id": <source id>, "decision": "keep|remove", "new_relevance": 0.0-1.0, "reason": "..."}}],
"gaps": ["..."], "summary": "2-3 sentences on how the intelligence needs changed"}}"""


def reassess_after_context_change(company_id: int, change_note: str) -> dict:
    s = get_session()
    run = JobRun(company_id=company_id, job_type="context_reassessment")
    s.add(run)
    s.commit()
    try:
        company = s.get(Company, company_id)
        company.context_version += 1
        s.commit()
        active_comps = s.query(Competitor).filter(Competitor.company_id == company_id, Competitor.status == "active").all()
        comp_txt = "\n".join(f"{x.id} | {x.name} ({x.kind}) | {x.url} | {x.why_relevant[:150]}" for x in active_comps) or "(none)"
        active = s.query(Source).filter(Source.company_id == company_id, Source.status.in_(["approved", "pending"]), Source.category != "internal").all()
        src_txt = "\n".join(f"{x.id} | {x.category} | {x.name} | {x.url[:120]} | reason: {x.reason[:150]}" for x in active)
        data = llm.complete(REASSESS_PROMPT.format(change=change_note, profile=profile_text(company_id)[:8000], competitors=comp_txt, sources=src_txt), temperature=0.2)
        if isinstance(data, list):
            data = {"decisions": data}
        elif not isinstance(data, dict):
            data = {}

        # Reassess competitors
        comp_by_id = {x.id: x for x in active_comps}
        comps_removed, comps_kept, comps_added = [], [], []
        for cd in data.get("competitor_decisions", []):
            if not isinstance(cd, dict):
                continue
            cp = comp_by_id.get(int(cd.get("id", -1))) if str(cd.get("id", "")).lstrip("-").isdigit() else None
            if not cp:
                continue
            if cd.get("decision") == "remove":
                cp.status = "removed"
                comps_removed.append({"id": cp.id, "name": cp.name, "reason": cd.get("reason", "")})
            else:
                comps_kept.append({"id": cp.id, "name": cp.name, "reason": cd.get("reason", "")})
        existing_comp_names = {x.name.lower() for x in active_comps}
        new_comp_cands = [
            nc for nc in (data.get("new_competitors") or [])
            if isinstance(nc, dict) and nc.get("name") and nc["name"].lower() not in existing_comp_names
            and web.domain(nc.get("website", "")) != web.domain(company.url)
        ][:4]
        new_comp_sources = []
        if new_comp_cands:
            with ThreadPoolExecutor(max_workers=4) as ex:
                new_comp_cands = list(ex.map(_verify_competitor, new_comp_cands))
            for nc in new_comp_cands:
                if not nc.get("verified"):
                    continue
                row = Competitor(
                    company_id=company_id, name=nc["name"], url=nc.get("website", ""), kind=nc.get("kind", "direct"),
                    description=nc.get("description", ""), why_relevant=nc.get("why_relevant", ""),
                    evidence_url=nc.get("evidence_url", "") or nc.get("website", ""), verified=True, status="active",
                )
                s.add(row)
                s.flush()
                comps_added.append({"id": row.id, "name": row.name, "url": row.url, "reason": row.why_relevant})
                new_comp_sources += _competitor_source_candidates(row)
        s.commit()

        by_id = {x.id: x for x in active}
        removed, kept = [], []
        for d in data.get("decisions", []):
            if not isinstance(d, dict):
                continue
            src = by_id.get(int(d.get("id", -1))) if str(d.get("id", "")).lstrip("-").isdigit() else None
            if not src:
                continue
            src.specificity = float(d.get("new_relevance", src.specificity) or src.specificity)
            if d.get("decision") == "remove":
                src.status = "removed"
                src.validation = {**src.validation, "removed_reason": d.get("reason", ""), "removed_at_version": company.context_version}
                removed.append({"id": src.id, "name": src.name, "reason": d.get("reason", "")})
            else:
                kept.append({"id": src.id, "name": src.name, "reason": d.get("reason", "")})
        s.commit()
        gaps = data.get("gaps", [])
        extra = "\nCONTEXT CHANGE: " + change_note + "\nGAPS TO FILL: " + "; ".join(gaps) + "\nOnly propose NEW sources that fill these gaps.\n"
        new_cands = new_comp_sources + propose_sources(company_id, extra=extra)
        with ThreadPoolExecutor(max_workers=6) as ex:
            new_cands = list(ex.map(validator.validate, new_cands))
        new_rows = _save_sources(s, company_id, new_cands, discovered_by="context_update")
        for r in new_rows:
            if r.validation.get("recommended"):
                r.status = "approved"
        s.commit()
        added = [{"id": r.id, "name": r.name, "status": r.status, "reason": r.reason} for r in new_rows]
        md = [f"# Signal Stack reassessment — context v{company.context_version}", "", f"**What changed:** {change_note}", "",
              f"**Summary:** {data.get('summary', '')}", "",
              f"## Competitors Reassessed (added {len(comps_added)}, removed {len(comps_removed)}, kept {len(comps_kept)})"]
        md += [f"- ✅ Added **{c['name']}** ({c['url']}) — {c['reason']}" for c in comps_added]
        md += [f"- ❌ Removed **{c['name']}** — {c['reason']}" for c in comps_removed]
        md += [f"- Kept **{c['name']}** — {c['reason']}" for c in comps_kept]
        if not (comps_added or comps_removed or comps_kept):
            md.append("- unchanged")
        md += ["", f"## Sources Removed ({len(removed)})"]
        md += [f"- ❌ **{r['name']}** — {r['reason']}" for r in removed] or ["- none"]
        md += ["", f"## Sources Added ({len(added)})"] + ([f"- ✅ **{a['name']}** ({a['status']}) — {a['reason']}" for a in added] or ["- none"])
        md += ["", f"## Sources Kept ({len(kept)})"] + [f"- {k['name']} — {k['reason']}" for k in kept]
        md += ["", "## Identified gaps"] + [f"- {g}" for g in gaps]
        report = "\n".join(md)
        s.add(Audit(company_id=company_id, kind="context_change", report_md=report,
                    data={"change": change_note, "competitors_added": comps_added, "competitors_removed": comps_removed,
                          "competitors_kept": comps_kept, "removed": removed, "added": added, "kept": kept, "gaps": gaps}))
        run.status, run.stats = "success", {
            "competitors_added": len(comps_added), "competitors_removed": len(comps_removed),
            "removed": len(removed), "added": len(added), "kept": len(kept),
        }
    except Exception as e:
        run.status, run.error = "failed", str(e)
        raise
    finally:
        run.finished_at = utcnow()
        s.commit()
        s.close()
    return {"report": report, **run.stats}
