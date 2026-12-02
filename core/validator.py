"""Source validation: robots/liveness, recency, credibility, feed discovery and type resolution."""
from __future__ import annotations

import re
from datetime import datetime
from urllib.parse import urlencode

import feedparser

from core import web
from db.models import utcnow

HIGH_CRED_TLDS = (".gov", ".gov.uk", ".gov.in", ".nic.in", ".gc.ca", ".gov.au", ".europa.eu", ".edu", ".ac.uk", ".int")
FORUM_DOMAINS = ("reddit.com", "quora.com", "news.ycombinator.com", "stackexchange.com", "stackoverflow.com", "trustpilot.com",
                 "glassdoor.com", "ambitionbox.com", "g2.com", "capterra.com", "play.google.com", "mouthshut.com")


def news_rss_url(query: str) -> str:
    return "https://www.bing.com/news/search?" + urlencode({"q": query, "format": "rss"})


def hn_url(query: str) -> str:
    return "https://hn.algolia.com/api/v1/search_by_date?" + urlencode({"query": query, "tags": "story", "hitsPerPage": 20})


def search_url(query: str) -> str:
    return "search:" + query


def domain_credibility(url: str) -> float:
    d = web.domain(url)
    if d == "gov.uk" or any(d.endswith(t) for t in HIGH_CRED_TLDS):
        return 0.95
    if any(f in d for f in FORUM_DOMAINS):
        return 0.5
    return 0.7


def recency_score(newest: datetime | None) -> float:
    if not newest:
        return 0.4
    days = (utcnow() - newest).days
    if days <= 7:
        return 1.0
    if days <= 30:
        return 0.8
    if days <= 90:
        return 0.5
    return 0.2


def _feed_stats(content: bytes) -> tuple[int, datetime | None]:
    f = feedparser.parse(content)
    dates = [web.parse_date(e.get("published") or e.get("updated")) for e in f.entries]
    dates = [d for d in dates if d]
    return len(f.entries), (max(dates) if dates else None)


def resolve_site(url: str) -> dict:
    """Fetch a site URL; detect RSS/Atom feeds or fall back to HTML page monitoring."""
    out = {"ok": False, "type": "html", "url": url, "items": 0, "newest": None, "error": "", "robots_ok": True}
    if not web.robots_allowed(url):
        out.update(robots_ok=False, error="robots.txt disallows crawling")
        return out
    try:
        r = web.fetch(url)
    except Exception as e:
        out["error"] = f"fetch failed: {e}"[:300]
        return out
    if r.status_code >= 400:
        out["error"] = f"HTTP {r.status_code}"
        return out
    ctype = r.headers.get("content-type", "")
    if "xml" in ctype or "rss" in ctype or r.text.lstrip().startswith("<?xml"):
        n, newest = _feed_stats(r.content)
        if n:
            out.update(ok=True, type="rss", url=str(r.url), items=n, newest=newest)
            return out
    feeds = web.find_feeds(r.text, str(r.url))
    for f in feeds[:2]:
        try:
            if not web.robots_allowed(f):
                continue
            fr = web.fetch(f)
            n, newest = _feed_stats(fr.content)
            if n:
                out.update(ok=True, type="rss", url=f, items=n, newest=newest, page_url=str(r.url))
                return out
        except Exception:
            continue
    ex = web.extract(r.text, str(r.url))
    links = web.page_links(r.text, str(r.url))
    out.update(ok=True, type="html", url=str(r.url), items=len(links), newest=ex["date"])
    return out


def validate(candidate: dict) -> dict:
    """candidate: {type, url|query, name, category, specificity, credibility, ...} -> enriched dict with scores."""
    t = candidate.get("type", "site")
    v = {"checked_at": utcnow().isoformat()}
    newest = None
    cred = 0.5
    if t == "news_query":
        q = (candidate.get("query") or candidate.get("url") or "").strip()
        if not q:
            v.update(ok=False, items=0, error="empty query")
        else:
            res = web.news_search(q, max_results=15)
            dates = [r["published"] for r in res if r.get("published")]
            newest = max(dates) if dates else None
            candidate["url"] = news_rss_url(q)
            v.update(ok=bool(res), items=len(res), newest=newest.isoformat() if newest else None,
                     sample=[r["title"] for r in res[:3]], error="" if res else "no results")
            cred = 0.7
    elif t == "hn_query":
        import httpx

        q = (candidate.get("query") or candidate.get("url") or "").strip()
        candidate["url"] = hn_url(q)
        try:
            hits = httpx.get(candidate["url"], timeout=15).json().get("hits", []) if q else []
        except Exception as e:
            hits, v["error"] = [], str(e)
        dates = [web.parse_date(h.get("created_at")) for h in hits]
        dates = [d for d in dates if d]
        newest = max(dates) if dates else None
        v.update(ok=bool(hits), items=len(hits), newest=newest.isoformat() if newest else None, sample=[h.get("title") for h in hits[:3]])
        cred = 0.5
    elif t == "web_search":
        q = (candidate.get("query") or candidate.get("url") or "").strip()
        candidate["url"] = search_url(q)
        res = web.web_search(q, max_results=10) if q else []
        v.update(ok=bool(res), items=len(res), newest=None, sample=[r["title"] for r in res[:3]], error="" if res else "no results")
        cred = 0.5
    else:  # site / rss / html
        u = (candidate.get("url") or candidate.get("query") or "").strip()
        if u and not u.startswith("http"):
            u = "https://" + u
        if not u:
            v.update(ok=False, items=0, error="empty url")
        else:
            r = resolve_site(u)
            candidate["type"] = r["type"]
            candidate["url"] = r["url"]
            newest = r["newest"]
            v.update(ok=r["ok"], items=r["items"], newest=newest.isoformat() if newest else None, error=r["error"], robots_ok=r["robots_ok"],
                     page_url=r.get("page_url", ""))
            cred = domain_credibility(candidate["url"])
    if isinstance(newest, str):
        newest = web.parse_date(newest)
    candidate["recency"] = recency_score(newest)
    llm_cred = float(candidate.get("credibility", cred) or cred)
    candidate["credibility"] = round(0.6 * cred + 0.4 * llm_cred, 2)
    candidate["specificity"] = round(float(candidate.get("specificity", 0.6) or 0.6), 2)
    candidate["validation"] = v
    candidate["recommended"] = bool(v.get("ok")) and candidate["specificity"] >= 0.5 and candidate["credibility"] >= 0.45 and (
        candidate["recency"] >= 0.4 or t in ("web_search",)
    )
    return candidate


def clean_name(s: str) -> str:
    return re.sub(r"\s+", " ", s or "").strip()[:280]
