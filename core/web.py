"""Polite HTTP layer: robots.txt compliance, per-domain rate limiting, text extraction, search."""
from __future__ import annotations

import hashlib
import html as _html
import re
import threading
import time
import urllib.robotparser
from datetime import datetime, timezone
from urllib.parse import parse_qs, urljoin, urlparse, urlunparse, urlencode

import httpx

from core import config

_robots: dict[str, urllib.robotparser.RobotFileParser | None] = {}
_domain_last: dict[str, float] = {}
_lock = threading.Lock()

HEADERS = {
    "User-Agent": config.USER_AGENT,
    "Accept": "text/html,application/xhtml+xml,application/xml,application/rss+xml;q=0.9,*/*;q=0.8",
    "Accept-Language": "en-US,en;q=0.8",
}

TRACKING_PARAMS = {"utm_source", "utm_medium", "utm_campaign", "utm_term", "utm_content", "fbclid", "gclid", "ref", "ocid", "cvid"}
AD_DOMAINS = {"bing.com", "duckduckgo.com", "googleadservices.com", "doubleclick.net"}


class RobotsDisallowed(Exception):
    pass


def normalize_url(url: str) -> str:
    try:
        p = urlparse(url.strip())
        q = {k: v for k, v in parse_qs(p.query).items() if k.lower() not in TRACKING_PARAMS}
        path = p.path.rstrip("/") or "/"
        return urlunparse((p.scheme.lower() or "https", p.netloc.lower().removeprefix("www."), path, "", urlencode(q, doseq=True), ""))
    except Exception:
        return url


def domain(url: str) -> str:
    return urlparse(url).netloc.lower().removeprefix("www.")


def sha(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8", "ignore")).hexdigest()


def _get_robots(url: str):
    p = urlparse(url)
    base = f"{p.scheme}://{p.netloc}"
    if base in _robots:
        return _robots[base]
    rp = urllib.robotparser.RobotFileParser()
    try:
        r = httpx.get(base + "/robots.txt", headers=HEADERS, timeout=10, follow_redirects=True)
        if r.status_code >= 400:
            rp = None  # no robots file => allowed
        else:
            rp.parse(r.text.splitlines())
    except Exception:
        rp = None
    _robots[base] = rp
    return rp


def robots_allowed(url: str) -> bool:
    rp = _get_robots(url)
    if rp is None:
        return True
    try:
        return rp.can_fetch(config.USER_AGENT, url)
    except Exception:
        return True


def _polite_wait(url: str):
    d = domain(url)
    with _lock:
        wait = config.CRAWL_DELAY - (time.time() - _domain_last.get(d, 0))
        if wait > 0:
            time.sleep(wait)
        _domain_last[d] = time.time()


def fetch(url: str, timeout: float = 20, check_robots: bool = True, extra_headers: dict | None = None) -> httpx.Response:
    if check_robots and not robots_allowed(url):
        raise RobotsDisallowed(f"robots.txt disallows {url}")
    _polite_wait(url)
    h = dict(HEADERS)
    if extra_headers:
        h.update(extra_headers)
    return httpx.get(url, headers=h, timeout=timeout, follow_redirects=True)


def extract(html: str, url: str = "") -> dict:
    """Return {'text', 'title', 'date'} using trafilatura."""
    import trafilatura

    text = trafilatura.extract(html, url=url, include_comments=False, include_tables=False, favor_recall=True) or ""
    title, date = "", None
    try:
        md = trafilatura.extract_metadata(html, default_url=url)
        if md:
            title = md.title or ""
            if md.date:
                date = parse_date(md.date)
    except Exception:
        pass
    if not title:
        m = re.search(r"<title[^>]*>(.*?)</title>", html, flags=re.S | re.I)
        title = re.sub(r"\s+", " ", m.group(1)).strip() if m else ""
    return {"text": _html.unescape(text), "title": _html.unescape(title), "date": date}


def parse_date(s) -> datetime | None:
    if not s:
        return None
    if isinstance(s, datetime):
        return s.replace(tzinfo=None)
    from email.utils import parsedate_to_datetime

    s = str(s).strip()
    for fn in (
        lambda x: parsedate_to_datetime(x),
        lambda x: datetime.fromisoformat(x.replace("Z", "+00:00")),
        lambda x: datetime.strptime(x[:10], "%Y-%m-%d"),
        lambda x: datetime.strptime(x[:14], "%Y%m%d%H%M%S"),
    ):
        try:
            d = fn(s)
            if d.tzinfo:
                d = d.astimezone(timezone.utc).replace(tzinfo=None)
            return d
        except Exception:
            continue
    return None


def page_links(html: str, base_url: str, same_domain: bool = True) -> list[tuple[str, str]]:
    """Return [(absolute_url, anchor_text)]."""
    out, seen = [], set()
    for m in re.finditer(r'<a\s[^>]*href=["\']([^"\'#]+)["\'][^>]*>(.*?)</a>', html, flags=re.S | re.I):
        href, txt = m.group(1), re.sub(r"<[^>]+>|\s+", " ", m.group(2)).strip()
        u = urljoin(base_url, href)
        if not u.startswith("http"):
            continue
        if same_domain and domain(u) != domain(base_url):
            continue
        n = normalize_url(u)
        if n in seen:
            continue
        seen.add(n)
        out.append((u, txt[:120]))
    return out


def find_feeds(html: str, base_url: str) -> list[str]:
    feeds = []
    for m in re.finditer(r"<link[^>]+>", html, flags=re.I):
        tag = m.group(0)
        if re.search(r'type=["\']application/(rss|atom)\+xml', tag, flags=re.I):
            h = re.search(r'href=["\']([^"\']+)', tag)
            if h:
                feeds.append(urljoin(base_url, h.group(1)))
    return feeds


# ----------------------------------------------------------------------------- search
def web_search(query: str, max_results: int = 8) -> list[dict]:
    """Metasearch via the `ddgs` library. Returns [{'title','url','snippet'}]."""
    try:
        from ddgs import DDGS

        with DDGS() as d:
            res = d.text(query, max_results=max_results) or []
        out = []
        for r in res:
            u = r.get("href", "")
            if not u or domain(u) in AD_DOMAINS or "aclick" in u or "/y.js" in u:
                continue  # drop sponsored results
            out.append({"title": _html.unescape(r.get("title", "")), "url": u, "snippet": _html.unescape(r.get("body", ""))})
        return out
    except Exception:
        return []


def news_search(query: str, max_results: int = 10) -> list[dict]:
    """Bing News RSS (allowed by bing robots.txt, personal/non-commercial use)."""
    import feedparser

    url = "https://www.bing.com/news/search?" + urlencode({"q": query, "format": "rss"})
    try:
        r = fetch(url)
        feed = feedparser.parse(r.content)
    except Exception:
        return []
    out = []
    for e in feed.entries[:max_results]:
        link = e.get("link", "")
        qs = parse_qs(urlparse(link).query)
        if "url" in qs:
            link = qs["url"][0]
        out.append(
            {
                "title": _html.unescape(e.get("title", "")),
                "url": link,
                "snippet": _html.unescape(re.sub(r"<[^>]+>", "", e.get("summary", ""))),
                "published": parse_date(e.get("published")),
                "publisher": e.get("news_source", "") or e.get("source", {}).get("title", "") if isinstance(e.get("source"), dict) else e.get("news_source", ""),
            }
        )
    return out
