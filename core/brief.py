"""Monday Morning Brief generator. The LLM synthesises ONLY from ranked, evidence-backed signals and may only cite signal IDs
that exist; evidence links/quotes are rendered from the database, never from model output."""
from __future__ import annotations

from datetime import timedelta

from rapidfuzz import fuzz
from sqlalchemy import or_

from core import llm
from core.research import profile_text
from db.models import Action, Brief, Company, InternalDoc, JobRun, RawItem, Signal, Source, get_session, utcnow

CATS = [("customers", "Customer Signals"), ("competitors", "Competitor Intelligence"), ("market", "Market Intelligence"),
        ("internal", "Internal Business Intelligence")]

BRIEF_PROMPT = """You are writing the Monday Morning Intelligence Brief for the founder/CEO of {name}.

COMPANY CONTEXT:
{profile}

RANKED SIGNALS THIS PERIOD (id | category | score | type | what happened | why it matters | evidence quote):
{signals}

Write decision-relevant synthesis. RULES:
- Use ONLY the signals above; cite them by id in "signal_ids". Never invent developments, numbers or sources.
- Do NOT write raw signal IDs like "(241)" inside your text fields; put IDs ONLY in "signal_ids" (links are rendered automatically).
- Do NOT claim an undated signal (marked "date=unknown") happened "this week"; treat it as a standing customer/market observation discovered this period.
- Do NOT describe a single customer post as a "recurring" complaint unless multiple distinct signals support it.
- Every point must explain the business implication for {name} specifically (segments, products, channels, markets). No generic advice.
- For "opportunities": identify AT LEAST 3 distinct, actionable strategic opportunities (aim for 3-5) grounded in the signals above (including strategic openings created by competitor moves, customer pain points, or market shifts). Only return fewer than 3 if fewer than 3 distinct supported opportunities exist, and note why in "limitations".
- Owners should be roles (Founder/CEO, Marketing, Sales, Product, Partnerships, Ops, Counselling team, etc.).

Return JSON:
{{"executive_summary": [{{"headline": "...", "so_what": "...", "signal_ids": [..]}}],  // the 5 most important (fewer if fewer exist)
"category_insights": {{"customers": "2-4 sentence synthesis or empty", "competitors": "...", "market": "...", "internal": "..."}},
"opportunities": [{{"title": "...", "evidence_summary": "...", "impact": "...", "next_step": "...", "priority": "high|medium|low", "signal_ids": [..]}}],
"risks": [{{"title": "...", "possible_impact": "...", "urgency": "high|medium|low", "signal_ids": [..]}}],
"actions": [{{"action": "...", "reason": "...", "owner": "...", "priority": "P1|P2|P3", "signal_ids": [..]}}],
"watch": [{{"topic": "...", "why_watch": "...", "signal_ids": [..]}}],
"limitations": ["..."]}}"""


def _sig_line(sg: Signal) -> str:
    dt = sg.happened_at.strftime("%Y-%m-%d") if sg.happened_at else "unknown"
    sent = f" | sentiment={sg.sentiment}" if sg.sentiment else ""
    alts = f" | alternatives={sg.alternatives_considered}" if sg.alternatives_considered else ""
    return (f"{sg.id} | {sg.category} | date={dt} | {sg.score:.0f} | {sg.signal_type}{sent}{alts} | "
            f"{sg.competitor_name + ': ' if sg.competitor_name else ''}{sg.what_happened[:280]}"
            f" | {sg.why_it_matters[:280]} | \"{sg.evidence_quote[:180]}\"")


def generate_brief(company_id: int, days: int = 7, trigger: str = "manual", job_run_id: int | None = None) -> Brief:
    s = get_session()
    run = None
    if job_run_id is None:
        run = JobRun(company_id=company_id, job_type="brief", trigger=trigger)
        s.add(run)
        s.commit()
    try:
        company = s.get(Company, company_id)
        end = utcnow()
        start = end - timedelta(days=days)
        q = (
            s.query(Signal, RawItem, Source)
            .join(RawItem, Signal.item_id == RawItem.id)
            .join(Source, RawItem.source_id == Source.id)
            .filter(Signal.company_id == company_id, Signal.material == True)  # noqa
            .filter(or_(Signal.happened_at >= start, (Signal.happened_at == None) & (RawItem.discovered_at >= start)))  # noqa
            .order_by(Signal.score.desc())
        )
        rows = q.all()
        by_cat: dict[str, list] = {c: [] for c, _ in CATS}
        for sg, it, src in rows:
            cat_list = by_cat.setdefault(sg.category, [])
            # de-duplicate near-identical stories within a category (corroboration is already reflected in score/why_ranked)
            if any(fuzz.token_set_ratio(sg.what_happened, kept[0].what_happened) >= 75 for kept in cat_list):
                continue
            cat_list.append((sg, it, src))
        top = []
        for c in by_cat:
            top += by_cat[c][:10]
        top.sort(key=lambda r: -r[0].score)
        sig_map = {sg.id: (sg, it, src) for sg, it, src in rows}

        # coverage stats
        n_sources = s.query(Source).filter(Source.company_id == company_id, Source.status == "approved").count()
        n_items = s.query(RawItem).filter(RawItem.company_id == company_id, RawItem.discovered_at >= start).count()
        n_unanalysed = s.query(RawItem).filter(RawItem.company_id == company_id, RawItem.analyzed == False, RawItem.duplicate_of == None).count()  # noqa
        last_crawl = s.query(JobRun).filter(JobRun.company_id == company_id, JobRun.job_type == "crawl").order_by(JobRun.id.desc()).first()

        synth = {}
        if top:
            synth = llm.complete(
                BRIEF_PROMPT.format(name=company.name, profile=profile_text(company_id)[:5000], signals="\n".join(_sig_line(r[0]) for r in top)),
                temperature=0.3,
            )
            if not isinstance(synth, dict):
                synth = {}

        def valid_ids(ids):
            out = []
            for i in ids or []:
                try:
                    i = int(i)
                except Exception:
                    continue
                if i in sig_map:
                    out.append(i)
            return out

        cited: set[int] = set()

        def refs(ids):
            ids = valid_ids(ids)
            cited.update(ids)
            return " ".join(f"[[S{i}]](#s{i})" for i in ids)

        md = [f"# Monday Morning Intelligence Brief — {company.name}",
              f"*Period: {start:%d %b %Y} → {end:%d %b %Y} · Generated {end:%d %b %Y %H:%M} UTC · Context v{company.context_version}*", "",
              f"> **Coverage:** {n_sources} approved sources monitored · {n_items} items collected this period · {len(rows)} material signals"
              + (f" · last crawl: {last_crawl.status} ({(last_crawl.stats or {}).get('errors', 0)} source errors)" if last_crawl else ""),
              "> Evidence (quotes & links) is shown separately from **Interpretation** (AI analysis). Signal references like [S12] link to the Source Appendix. Items lacking a publication date are labelled *date unknown* and kept out of \"this week\" claims."]
        if (company.research or {}).get("interview_note"):
            md.append(f"> **Demo context notice:** {company.research['interview_note']}")
        md.append("")

        # 1 Executive summary
        md.append("## 1. Executive Summary")
        es = [e for e in synth.get("executive_summary", []) if isinstance(e, dict) and valid_ids(e.get("signal_ids"))][:5]
        if es:
            for i, e in enumerate(es, 1):
                md.append(f"{i}. **{e.get('headline', '')}** — {e.get('so_what', '')} {refs(e.get('signal_ids'))}")
        else:
            md.append("_No material developments were detected in this period. No news has been manufactured to fill this section._")
        md.append("")

        # 2-5 categories
        ci = synth.get("category_insights")
        ci_dict = ci if isinstance(ci, dict) else {}
        for n, (cat, title) in enumerate(CATS, 2):
            md.append(f"## {n}. {title}")
            items = by_cat.get(cat, [])[:6]
            if not items:
                md.append(f"_No material {cat} developments detected this period._")
                if cat == "internal":
                    md.append("_No internal data was analysed for this period. Upload CRM exports, transcripts or feedback in the Source Manager to enable this section._")
                md.append("")
                continue
            if cat == "internal":
                docs = s.query(InternalDoc).filter(InternalDoc.company_id == company_id).all()
                labels = [f"{d.filename}: {d.label}" for d in docs if d.label]
                if labels:
                    md.append("> **Internal upload notice:** " + " · ".join(labels) + "\n")
            insight = ci_dict.get(cat, "")
            if insight:
                md.append(f"**Interpretation:** {insight}\n")
            if cat == "customers":
                # Group all customer signals in period to separate recurring themes (count >= 2) from single reports
                all_cust = [r for r in rows if r[0].category == "customers"]
                clusters: list[list] = []
                for r in all_cust:
                    placed = False
                    for cl in clusters:
                        if fuzz.token_set_ratio(r[0].what_happened, cl[0][0].what_happened) >= 60:
                            cl.append(r)
                            placed = True
                            break
                    if not placed:
                        clusters.append([r])
                recurring = [cl for cl in clusters if len(cl) >= 2]
                if recurring:
                    md.append("**Recurring customer themes (≥2 distinct reports):**")
                    for cl in recurring[:4]:
                        c_refs = " ".join(f"[[S{x[0].id}]](#s{x[0].id})" for x in cl)
                        for x in cl:
                            cited.add(x[0].id)
                        sents = sorted({x[0].sentiment for x in cl if x[0].sentiment and x[0].sentiment != "unknown"})
                        alts = sorted({a.strip() for x in cl for a in (x[0].alternatives_considered or "").split(",") if a.strip()})
                        md.append(f"- **{cl[0][0].what_happened[:140]}** — **{len(cl)} reports** {c_refs}"
                                  + (f" · *Sentiment:* {', '.join(sents)}" if sents else "")
                                  + (f" · *Alternatives named:* {', '.join(alts[:5])}" if alts else ""))
                    md.append("\n**Individual customer signals (single-source observations unless clustered above):**")
                else:
                    md.append("_All customer signals below are single-source observations (no repeated multi-post theme yet this period)._\n")
            for sg, it, src in items:
                cited.add(sg.id)
                tag = {"opportunity": "🟢 Opportunity", "threat": "🔴 Threat", "neutral": "⚪ Neutral"}[sg.signal_type]
                who = f"**{sg.competitor_name}** — " if sg.competitor_name else ""
                date = sg.happened_at.strftime("%d %b %Y") if sg.happened_at else f"date unknown (discovered {it.discovered_at:%d %b %Y})"
                sent_badge = f" · sentiment: `{sg.sentiment}`" if sg.sentiment and (cat in ("customers", "internal") or sg.sentiment != "unknown") else ""
                ev_label = "Evidence (verbatim quote)" if sg.evidence_verified else "Evidence (raw source snippet)"
                md.append(f"- {who}**{sg.what_happened}** ({date}) · {tag}{sent_badge} · score {sg.score:.0f} [[S{sg.id}]](#s{sg.id})")
                md.append(f"  - *{ev_label}:* \"{sg.evidence_quote[:280]}\" — [{src.name}]({it.url})")
                if sg.customer_language:
                    md.append(f"  - *Customer language:* \"{sg.customer_language[:200]}\"")
                if sg.alternatives_considered:
                    md.append(f"  - *Alternatives considered:* {sg.alternatives_considered[:200]}")
                md.append(f"  - *Why it matters (interpretation):* {sg.why_it_matters}")
                md.append(f"  - *Area:* {sg.business_area} · *Urgency:* {sg.urgency:.0f}/5 · *Why ranked:* {sg.why_ranked}")
            md.append("")

        # 6 opportunities
        md.append("## 6. Opportunities Identified")
        opps = [o for o in synth.get("opportunities", []) if isinstance(o, dict) and valid_ids(o.get("signal_ids"))]
        if opps:
            md.append("| # | Opportunity | Evidence | Impact | Next step | Priority |\n|---|---|---|---|---|---|")
            for i, o in enumerate(opps, 1):
                md.append(f"| {i} | **{o.get('title', '')}** | {o.get('evidence_summary', '')} {refs(o.get('signal_ids'))} | {o.get('impact', '')} | {o.get('next_step', '')} | {str(o.get('priority', '')).upper()} |")
            if len(opps) < 3:
                md.append(f"\n_Only {len(opps)} evidence-backed opportunit{'y' if len(opps) == 1 else 'ies'} found this period; we do not pad this list._")
        else:
            md.append("_No evidence-backed opportunities identified this period._")
        md.append("")

        # 7 risks
        md.append("## 7. Risks & Threats")
        risks = [r for r in synth.get("risks", []) if isinstance(r, dict) and valid_ids(r.get("signal_ids"))]
        if risks:
            md.append("| Risk | Possible impact | Urgency | Evidence |\n|---|---|---|---|")
            for r in risks:
                md.append(f"| **{r.get('title', '')}** | {r.get('possible_impact', '')} | {str(r.get('urgency', '')).upper()} | {refs(r.get('signal_ids'))} |")
        else:
            md.append("_No material risks detected this period._")
        md.append("")

        # 8 actions
        md.append("## 8. Recommended Actions for This Week")
        acts = [a for a in synth.get("actions", []) if isinstance(a, dict) and valid_ids(a.get("signal_ids"))]
        if acts:
            md.append("| Priority | Action | Reason | Suggested owner | Evidence |\n|---|---|---|---|---|")
            for a in sorted(acts, key=lambda a: str(a.get("priority", "P3"))):
                md.append(f"| {a.get('priority', '')} | **{a.get('action', '')}** | {a.get('reason', '')} | {a.get('owner', '')} | {refs(a.get('signal_ids'))} |")
        else:
            md.append("_No actions recommended — nothing material happened that warrants a change this week._")
        md.append("")

        # 9 watch
        md.append("## 9. What We Should Watch")
        watch = [w for w in synth.get("watch", []) if isinstance(w, dict) and valid_ids(w.get("signal_ids"))]
        if watch:
            for w in watch:
                md.append(f"- **{w.get('topic', '')}** — {w.get('why_watch', '')} {refs(w.get('signal_ids'))}")
        else:
            md.append("_No early-stage developments flagged._")
        md.append("")

        lim = list(synth.get("limitations", []))
        if n_unanalysed > 0:
            lim.append(f"{n_unanalysed} collected non-duplicate item(s) remain in the analysis backlog (per-run batch cap max_items=80); run 'Analyse new items only' or the next scheduled cycle to process them.")
        if last_crawl and (last_crawl.stats or {}).get("errors"):
            errs = [p for p in (last_crawl.stats or {}).get("per_source", []) if p.get("error")]
            lim.append(f"{len(errs)} source(s) could not be crawled in the last run (e.g. robots.txt restrictions or HTTP errors): "
                       + "; ".join(f"{e['name']}" for e in errs[:6]))
        if lim:
            md.append("### Limitations")
            md += [f"- {x}" for x in lim]
            md.append("")

        # 10 appendix
        md.append("## 10. Source Appendix")
        md.append("| Ref | Source | Link | Published | Discovered | Evidence snippet | Verification | Evidence strength | Source reliability |")
        md.append("|---|---|---|---|---|---|---|---|---|")
        for sid in sorted(cited, key=lambda i: -sig_map[i][0].score if i in sig_map else 0):
            if sid not in sig_map:
                continue
            sg, it, src = sig_map[sid]
            snippet = sg.evidence_quote[:160].replace("|", "/").replace("\n", " ")
            md.append(
                f"| <a id='s{sid}'></a>S{sid} | {src.name.replace('|', '/')} | [link]({it.url}) | {it.published_at:%Y-%m-%d} | {it.discovered_at:%Y-%m-%d} | \"{snippet}\" | "
                f"{sg.verification_status.replace('_', ' ')}{' · quote verified' if sg.evidence_verified else ' · raw snippet'} | {sg.evidence_strength:.2f} | {sg.source_reliability:.2f} |"
                if it.published_at else
                f"| <a id='s{sid}'></a>S{sid} | {src.name.replace('|', '/')} | [link]({it.url}) | not stated | {it.discovered_at:%Y-%m-%d} | \"{snippet}\" | "
                f"{sg.verification_status.replace('_', ' ')}{' · quote verified' if sg.evidence_verified else ' · raw snippet'} | {sg.evidence_strength:.2f} | {sg.source_reliability:.2f} |"
            )
        markdown = "\n".join(md)
        brief = Brief(company_id=company_id, job_run_id=job_run_id or (run.id if run else None), period_start=start, period_end=end, markdown=markdown,
                      data={"synthesis": synth, "signal_ids": sorted(cited), "coverage": {"sources": n_sources, "items": n_items, "signals": len(rows)}})
        s.add(brief)
        s.flush()
        for a in acts:
            s.add(Action(company_id=company_id, brief_id=brief.id, text=a.get("action", ""), reason=a.get("reason", ""), owner=a.get("owner", ""),
                         priority=a.get("priority", "P2")))
        if run:
            run.status, run.stats = "success", {"brief_id": brief.id, "signals": len(rows)}
        s.commit()
        s.refresh(brief)
        return brief
    except Exception as e:
        if run:
            run.status, run.error = "failed", str(e)
            s.commit()
        raise
    finally:
        if run:
            run.finished_at = utcnow()
            s.commit()
        s.close()


def to_html(markdown_text: str, title: str = "Monday Brief") -> str:
    import markdown as md

    body = md.markdown(markdown_text, extensions=["tables"])
    return f"""<!doctype html><html><head><meta charset="utf-8"><title>{title}</title>
<style>
:root{{--pure-black-brutal:#000000;--pure-white-brutal:#FFFFFF;--warning-red-brutal:#FF0000;--system-blue-brutal:#0000FF;--brutal-border-width:4px;--font-brutal:'Courier New',monospace}}
*{{border-radius:0;box-sizing:border-box}}
body{{background:var(--pure-white-brutal);color:var(--pure-black-brutal);font-family:var(--font-brutal);max-width:1100px;margin:28px auto;padding:24px;line-height:1.6;border:var(--brutal-border-width) solid var(--pure-black-brutal);box-shadow:8px 8px 0 var(--pure-black-brutal)}}
h1{{font-size:clamp(1.4rem,3vw,2.5rem);letter-spacing:-1px;text-transform:uppercase;border-bottom:var(--brutal-border-width) solid var(--pure-black-brutal);padding-bottom:8px;margin-top:0}}
h2{{font-size:1.35rem;letter-spacing:-0.5px;text-transform:uppercase;border-bottom:2px solid var(--pure-black-brutal);padding-bottom:4px;margin-top:28px}}
a{{color:var(--system-blue-brutal);text-decoration:underline;font-weight:700}}
a:hover{{background:#FFFF00;color:var(--pure-black-brutal)}}
.highlight{{background:#FFFF00;padding:2px 6px;font-weight:700}}
table{{border-collapse:collapse;width:100%;font-size:13px;border:var(--brutal-border-width) solid var(--pure-black-brutal);box-shadow:6px 6px 0 var(--pure-black-brutal);margin:14px 0}}
th{{background:var(--pure-black-brutal);color:var(--pure-white-brutal);text-transform:uppercase;padding:8px;border:2px solid var(--pure-black-brutal);text-align:left}}
td{{border:2px solid var(--pure-black-brutal);padding:8px;vertical-align:top;background:var(--pure-white-brutal)}}
blockquote{{background:var(--pure-white-brutal);margin:12px 0;padding:10px 14px;border:2px solid var(--pure-black-brutal);border-left:6px solid var(--pure-black-brutal)}}
code{{background:#FFFF00;padding:1px 4px;font-weight:700}}
</style></head><body>{body}</body></html>"""
