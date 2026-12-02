"""Monitoring engine: crawls approved sources, detects new/changed content, de-duplicates, stores history."""
from __future__ import annotations

import html as _html
import re
from datetime import timedelta

import feedparser
import httpx
from rapidfuzz import fuzz

from core import config, web
from db.models import Company, JobRun, RawItem, Source, get_session, utcnow

ARTICLE_FETCH_LIMIT = 3  # full-text fetches per source per run (politeness + speed)


def _strip(html: str) -> str:
    return re.sub(r"\s+", " ", _html.unescape(re.sub(r"<[^>]+>", " ", html or ""))).strip()


def _fetch_article(url: str) -> dict | None:
    try:
        if not web.robots_allowed(url):
            return None
        r = web.fetch(url, timeout=15)
        if r.status_code >= 400 or "html" not in r.headers.get("content-type", ""):
            return None
        ex = web.extract(r.text, str(r.url))
        if len(ex["text"]) < 200:
            return None
        return ex
    except Exception:
        return None


def _items_rss(src: Source) -> list[dict]:
    hdrs = {}
    if src.etag:
        hdrs["If-None-Match"] = src.etag
    if src.last_modified:
        hdrs["If-Modified-Since"] = src.last_modified
    r = web.fetch(src.url, extra_headers=hdrs)
    if r.status_code == 304:
        return []
    r.raise_for_status()
    src.etag = r.headers.get("etag", "")[:300]
    src.last_modified = r.headers.get("last-modified", "")[:300]
    feed = feedparser.parse(r.content)
    out = []
    for e in feed.entries[: config.MAX_ITEMS_PER_SOURCE]:
        out.append({
            "url": e.get("link", ""), "title": _strip(e.get("title", "")),
            "text": _strip(e.get("summary", "") or (e.get("content") or [{}])[0].get("value", "")),
            "published": web.parse_date(e.get("published") or e.get("updated")), "fetch_full": True,
        })
    return out


def _items_news(src: Source) -> list[dict]:
    from urllib.parse import parse_qs, urlparse

    q = parse_qs(urlparse(src.url).query).get("q", [""])[0]
    res = web.news_search(q, max_results=config.MAX_ITEMS_PER_SOURCE)
    return [{"url": r["url"], "title": r["title"], "text": r["snippet"], "published": r.get("published"),
             "publisher": r.get("publisher", ""), "fetch_full": True} for r in res if r.get("url")]


def _items_hn(src: Source) -> list[dict]:
    hits = httpx.get(src.url, timeout=20, headers={"User-Agent": config.USER_AGENT}).json().get("hits", [])
    out = []
    for h in hits[: config.MAX_ITEMS_PER_SOURCE]:
        link = h.get("url") or f"https://news.ycombinator.com/item?id={h.get('objectID')}"
        out.append({"url": link, "title": h.get("title", ""), "text": _strip(h.get("story_text") or h.get("title", "")),
                    "published": web.parse_date(h.get("created_at")), "fetch_full": False,
                    "discussion": f"https://news.ycombinator.com/item?id={h.get('objectID')}"})
    return out


def _items_search(src: Source) -> list[dict]:
    q = src.url.removeprefix("search:")
    m = re.search(r"site:([a-z0-9.-]+)", q, flags=re.I)
    site_filter = m.group(1).lower() if m else ""
    res = web.web_search(q, max_results=config.MAX_ITEMS_PER_SOURCE)
    out = []
    for r in res:
        if site_filter and site_filter not in web.domain(r["url"]):
            continue
        out.append({"url": r["url"], "title": r["title"], "text": r["snippet"], "published": None, "fetch_full": False})
    return out


def _items_html(src: Source) -> list[dict]:
    r = web.fetch(src.url)
    r.raise_for_status()
    ex = web.extract(r.text, str(r.url))
    out = []
    h = web.sha(ex["text"] or r.text)
    if h != src.page_hash:
        changed = bool(src.page_hash)
        src.page_hash = h
        out.append({"url": str(r.url), "title": ("[Page changed] " if changed else "[Page snapshot] ") + (ex["title"] or src.name),
                    "text": ex["text"][:6000], "published": ex["date"], "fetch_full": False, "snapshot": True, "changed": changed})
    # new article-like links on the page (blog/news listing pages)
    base_norm = web.normalize_url(str(r.url))
    base_depth = len([p for p in base_norm.split("/")[3:] if p])
    min_depth = max(1, min(base_depth, 2))
    for u, t in web.page_links(r.text, str(r.url)):
        u_norm = web.normalize_url(u)
        if u_norm == base_norm:
            continue
        path = [p for p in u_norm.split("/")[3:] if p]
        if len(path) < min_depth or len(t) < 25:
            continue
        if re.search(r"(login|signup|tag/|category/|author/|page/\d|privacy|terms|contact|careers?$|\.pdf$)", u.lower()):
            continue
        out.append({"url": u, "title": t, "text": "", "published": None, "fetch_full": True})
        if len(out) >= config.MAX_ITEMS_PER_SOURCE:
            break
    return out


FETCHERS = {"rss": _items_rss, "news_query": _items_news, "hn_query": _items_hn, "web_search": _items_search, "html": _items_html}


def crawl_source(s, src: Source, run_id: int | None, recent_titles: list[tuple[int, str]]) -> dict:
    stats = {"source_id": src.id, "name": src.name, "fetched": 0, "new": 0, "duplicates": 0, "changed": 0, "error": ""}
    src.last_checked = utcnow()
    fetcher = FETCHERS.get(src.type)
    if not fetcher:
        return stats
    try:
        items = fetcher(src)
    except web.RobotsDisallowed as e:
        src.fail_count += 1
        src.last_error = str(e)
        stats["error"] = str(e)
        return stats
    except Exception as e:
        src.fail_count += 1
        src.last_error = f"{type(e).__name__}: {e}"[:500]
        stats["error"] = src.last_error
        return stats
    stats["fetched"] = len(items)
    full_fetches = 0
    newest = src.newest_item_at
    for it in items:
        if not it.get("url"):
            continue
        n = web.normalize_url(it["url"])
        existing = s.query(RawItem).filter(RawItem.company_id == src.company_id, RawItem.url_norm == n).order_by(RawItem.version.desc()).first()
        if existing and not it.get("snapshot"):
            continue  # already seen -> not new
        if it.get("fetch_full") and full_fetches < ARTICLE_FETCH_LIMIT and len(it.get("text", "")) < 600:
            ex = _fetch_article(it["url"])
            full_fetches += 1
            if ex:
                it["text"] = (it.get("text", "") + "\n\n" + ex["text"]).strip()[:8000]
                it["title"] = it["title"] or ex["title"]
                it["published"] = it.get("published") or ex["date"]
        text = it.get("text", "") or it.get("title", "")
        if not text.strip():
            continue
        h = web.sha(text)
        if existing and existing.content_hash == h:
            continue
        dup = s.query(RawItem.id).filter(RawItem.company_id == src.company_id, RawItem.content_hash == h).first()
        dup_id = dup[0] if dup else None
        if not dup_id and it.get("title") and not it.get("snapshot"):
            for rid, t in recent_titles:
                if fuzz.token_set_ratio(it["title"], t) >= 92:
                    dup_id = rid
                    break
        prefix = f"Publisher: {it['publisher']}\n" if it.get("publisher") else ""
        row = RawItem(
            company_id=src.company_id, source_id=src.id, crawl_run_id=run_id, category=src.category, url=it["url"][:1500], url_norm=n[:1500],
            title=(it.get("title") or "")[:1000], published_at=it.get("published"), content_hash=h, text=(prefix + text)[:10000],
            snippet=(it.get("text") or it.get("title") or "")[:500], duplicate_of=dup_id,
            version=(existing.version + 1) if existing else 1, analyzed=bool(dup_id),
        )
        s.add(row)
        s.flush()
        if dup_id:
            stats["duplicates"] += 1
        else:
            stats["new"] += 1
            recent_titles.append((row.id, row.title))
        if existing:
            stats["changed"] += 1
        if row.published_at and (not newest or row.published_at > newest):
            newest = row.published_at
    src.newest_item_at = newest
    src.items_total += stats["new"]
    src.last_success = utcnow()
    src.fail_count = 0
    src.last_error = ""
    s.commit()
    return stats


def crawl_company(company_id: int, trigger: str = "manual", source_ids: list[int] | None = None, progress=None, respect_refresh: bool = True) -> dict:
    s = get_session()
    run = JobRun(company_id=company_id, job_type="crawl", trigger=trigger)
    s.add(run)
    s.commit()
    try:
        c = s.get(Company, company_id)
        company_refresh_days = int((c.settings or {}).get("source_refresh_days", 0) or 0) if c else 0
        q = s.query(Source).filter(Source.company_id == company_id, Source.type != "upload")
        if source_ids:
            q = q.filter(Source.id.in_(source_ids))
        else:
            q = q.filter(Source.status == "approved")
        sources = q.all()
        now = utcnow()
        since = now - timedelta(days=45)
        recent_titles = [(r.id, r.title) for r in s.query(RawItem.id, RawItem.title).filter(RawItem.company_id == company_id, RawItem.discovered_at >= since).all()]
        per_source, totals = [], {"sources": len(sources), "crawled": 0, "skipped_fresh": 0, "new": 0, "duplicates": 0, "changed": 0, "errors": 0}
        for i, src in enumerate(sources):
            if progress:
                progress(i / max(len(sources), 1), f"Crawling {src.name}")
            eff_days = src.refresh_days if (src.refresh_days or 0) > 0 else company_refresh_days
            if respect_refresh and source_ids is None and eff_days > 0 and src.last_success and (now - src.last_success) < timedelta(days=eff_days):
                totals["skipped_fresh"] += 1
                per_source.append({"source_id": src.id, "name": src.name, "fetched": 0, "new": 0, "duplicates": 0, "changed": 0, "skipped": True, "error": f"skipped (refreshed < {eff_days}d ago)"})
                continue
            st = crawl_source(s, src, run.id, recent_titles)
            per_source.append(st)
            totals["crawled"] += 1
            totals["new"] += st["new"]
            totals["duplicates"] += st["duplicates"]
            totals["changed"] += st["changed"]
            totals["errors"] += bool(st["error"])
            s.commit()
        run.stats = {**totals, "per_source": per_source}
        run.status = "success" if totals["errors"] == 0 else ("partial" if totals["errors"] < max(1, totals["crawled"]) else "failed")
        if run.status == "failed":
            run.error = "All sources failed"
        if c and c.stage == "stacked":
            c.stage = "monitored"
    except Exception as e:
        run.status, run.error = "failed", str(e)
        raise
    finally:
        run.finished_at = utcnow()
        s.commit()
        s.close()
    return dict(run.stats or {})
