"""Monthly Signal Stack audit: dead URLs, duplicates, inactive sources, declining relevance, new source discovery."""
from __future__ import annotations

from collections import defaultdict
from concurrent.futures import ThreadPoolExecutor
from datetime import timedelta

from rapidfuzz import fuzz

from core import validator, web
from db.models import Audit, JobRun, RawItem, Signal, Source, get_session, utcnow


def _check_alive(src: Source) -> dict:
    cand = {"type": "site" if src.type in ("rss", "html") else src.type, "url": src.url, "category": src.category,
            "specificity": src.specificity, "credibility": src.credibility}
    if src.type == "news_query":
        from urllib.parse import parse_qs, urlparse

        cand["query"] = parse_qs(urlparse(src.url).query).get("q", [""])[0]
    elif src.type == "hn_query":
        from urllib.parse import parse_qs, urlparse

        cand["query"] = parse_qs(urlparse(src.url).query).get("query", [""])[0]
    elif src.type == "web_search":
        cand["query"] = src.url.removeprefix("search:")
    try:
        v = validator.validate(cand)["validation"]
    except Exception as e:
        v = {"ok": False, "error": str(e)}
    return {"id": src.id, "ok": bool(v.get("ok")), "error": v.get("error", ""), "newest": v.get("newest")}


def run_audit(company_id: int, trigger: str = "manual", discover_new: bool = True) -> dict:
    s = get_session()
    run = JobRun(company_id=company_id, job_type="monthly_audit", trigger=trigger)
    s.add(run)
    s.commit()
    try:
        now = utcnow()
        sources = s.query(Source).filter(Source.company_id == company_id, Source.status.in_(["approved", "pending"]), Source.type != "upload").all()
        with ThreadPoolExecutor(max_workers=5) as ex:
            checks = {c["id"]: c for c in ex.map(_check_alive, sources)}

        dead, inactive, duplicates, declining = [], [], [], []
        for src in sources:
            c = checks[src.id]
            src.validation = {**src.validation, "last_audit": now.isoformat(), "audit_ok": c["ok"], "audit_error": c["error"]}
            if not c["ok"] and (src.fail_count >= 1 or "HTTP 4" in c["error"] or "robots" in c["error"]):
                dead.append({"id": src.id, "name": src.name, "url": src.url, "error": c["error"] or src.last_error})
            elif src.status == "approved" and src.last_success:
                stale_dated = src.newest_item_at is not None and src.newest_item_at < now - timedelta(days=30)
                empty_undated = src.newest_item_at is None and src.items_total == 0
                if stale_dated or empty_undated:
                    inactive.append({"id": src.id, "name": src.name, "newest": str(src.newest_item_at or "no items collected")})

        # duplicate sources: same normalised URL / near-identical queries / mostly-duplicate items
        seen = []
        for src in sources:
            key = web.normalize_url(src.url)
            for other in seen:
                if key == web.normalize_url(other.url) or (src.type == other.type and fuzz.ratio(src.url, other.url) >= 92):
                    duplicates.append({"id": src.id, "name": src.name, "duplicate_of": other.name})
                    break
            seen.append(src)
        dup_ratio = defaultdict(lambda: [0, 0])
        for it in s.query(RawItem).filter(RawItem.company_id == company_id, RawItem.discovered_at >= now - timedelta(days=60)).all():
            dup_ratio[it.source_id][0] += 1
            dup_ratio[it.source_id][1] += it.duplicate_of is not None
        for src in sources:
            tot, d = dup_ratio[src.id]
            if tot >= 5 and d / tot >= 0.6:
                duplicates.append({"id": src.id, "name": src.name, "duplicate_of": f"{d}/{tot} items already seen in other sources"})

        # declining relevance: zero-yield noise (>=5 analyzed items, 0 material) or 30d relevance drop
        rel = defaultdict(lambda: {"recent": [], "prev": [], "mat_recent": 0})
        q = s.query(Signal, RawItem).join(RawItem, Signal.item_id == RawItem.id).filter(Signal.company_id == company_id, Signal.created_at >= now - timedelta(days=60))
        for sg, it in q.all():
            bucket = "recent" if sg.created_at >= now - timedelta(days=30) else "prev"
            rel[it.source_id][bucket].append(sg.relevance if sg.material else 1)
            if bucket == "recent" and sg.material:
                rel[it.source_id]["mat_recent"] += 1
        for src in sources:
            r = rel[src.id]
            if len(r["recent"]) >= 3:
                avg_recent = sum(r["recent"]) / len(r["recent"])
                avg_prev = sum(r["prev"]) / len(r["prev"]) if r["prev"] else None
                zero_yield = len(r["recent"]) >= 5 and r["mat_recent"] == 0
                dropped = avg_prev is not None and avg_recent < avg_prev - 0.75
                if zero_yield or dropped:
                    declining.append({"id": src.id, "name": src.name, "avg_relevance_recent": round(avg_recent, 2),
                                      "avg_relevance_prev": round(avg_prev, 2) if avg_prev else None, "material_recent": r["mat_recent"]})
        for src in sources:
            if src.id in {d["id"] for d in dead}:
                src.status = "dead" if src.status == "approved" else src.status
        s.commit()

        new_sources = []
        if discover_new:
            from core.discovery import _save_sources, propose_sources

            existing = "\n".join(f"- {x.name}: {x.url[:100]}" for x in sources)
            cands = propose_sources(company_id, extra=f"\nEXISTING SOURCES (do not repeat):\n{existing}\nPropose up to 6 NEW high-value sources only.\n")
            with ThreadPoolExecutor(max_workers=5) as ex:
                cands = list(ex.map(validator.validate, cands))
            rows = _save_sources(s, company_id, cands, discovered_by="audit")
            new_sources = [{"id": r.id, "name": r.name, "reason": r.reason, "recommended": r.validation.get("recommended")} for r in rows]

        removals = {d["id"]: ("dead/unreachable", d["name"]) for d in dead}
        for d in duplicates:
            removals.setdefault(d["id"], ("duplicate", d["name"]))
        for d in inactive:
            removals.setdefault(d["id"], ("inactive (no new items in 30 days)", d["name"]))
        for d in declining:
            removals.setdefault(d["id"], ("declining relevance", d["name"]))

        healthy = len(sources) - len(removals)
        md = [f"# Monthly Source-Health Report — {now:%B %Y}", "",
              f"**Sources audited:** {len(sources)} · **Healthy:** {healthy} · **Dead:** {len(dead)} · **Duplicates:** {len(duplicates)} · "
              f"**Inactive:** {len(inactive)} · **Declining relevance:** {len(declining)} · **New candidates:** {len(new_sources)}", "",
              "## Dead / unreachable URLs"] + ([f"- **{d['name']}** — {d['error']} ({d['url'][:100]})" for d in dead] or ["- none"])
        md += ["", "## Duplicate sources"] + ([f"- **{d['name']}** — duplicates {d['duplicate_of']}" for d in duplicates] or ["- none"])
        md += ["", "## Inactive sources"] + ([f"- **{d['name']}** — newest item: {d['newest']}" for d in inactive] or ["- none"])
        md += ["", "## Declining relevance"] + ([f"- **{d['name']}** — avg relevance {d['avg_relevance_recent']} (prev {d['avg_relevance_prev']})" for d in declining] or ["- none / not enough history yet"])
        md += ["", "## Recommended removals"] + ([f"- {n} — {why}" for _, (why, n) in removals.items()] or ["- none"])
        md += ["", "## Recommended additions (newly discovered)"] + ([f"- {'⭐ ' if n['recommended'] else ''}**{n['name']}** — {n['reason']}" for n in new_sources] or ["- none"])
        report = "\n".join(md)
        data = {"dead": dead, "duplicates": duplicates, "inactive": inactive, "declining": declining, "new_sources": new_sources,
                "removals": [{"id": k, "why": v[0], "name": v[1]} for k, v in removals.items()]}
        s.add(Audit(company_id=company_id, kind="monthly", report_md=report, data=data))
        run.status = "success"
        run.stats = {k: len(v) for k, v in data.items()}
    except Exception as e:
        run.status, run.error = "failed", str(e)
        raise
    finally:
        run.finished_at = utcnow()
        s.commit()
        s.close()
    return {"report": report, **run.stats}
