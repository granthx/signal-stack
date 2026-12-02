# Cost Statement & Free-Tier Limitations

Signal Stack is built **exclusively with free, open-source software and genuinely free tiers**. Total recurring cost: **$0 / month**.

---

## 1. Component Cost Breakdown

| Layer | Technology / Service | Pricing Tier Used | Monthly Cost |
|---|---|---|---|
| Runtime & Language | Python 3.11+ | Open source (PSF) | $0 |
| Web Backend & UI | FastAPI + Uvicorn + Vanilla HTML/CSS/JS (Brutalist) | Open source (MIT / BSD) | $0 |
| ORM & Local DB | SQLAlchemy 2.0 + SQLite | Open source (MIT / Public Domain) | $0 |
| Cloud DB (deployed) | Neon PostgreSQL (or Supabase) | Free tier (0.5 GB storage, 190 compute hrs/mo) | $0 |
| Primary LLM | Google Gemini API (`gemini-3.5-flash-lite`) | Google AI Studio Free Tier | $0 |
| Fallback LLM | Groq API (`openai/gpt-oss-120b`) | Groq Developer Free Tier | $0 |
| Web Search | `ddgs` (metasearch) | Open source, no API key | $0 |
| News Feeds | Bing News RSS + public RSS/Atom + HN Algolia API | Free public feeds/API | $0 |
| Crawling & Parsing | `httpx`, `trafilatura`, `feedparser`, `urllib.robotparser`, `rapidfuzz` | Open source | $0 |
| File Ingestion | `pandas`, `openpyxl`, `pypdf` | Open source | $0 |
| Scheduling | APScheduler (local) + GitHub Actions Cron (cloud) | Open source + GitHub Free (2,000 mins/mo) | $0 |
| Hosting (optional) | Render Free Web Service | Free tier | $0 |
| **Total** | | | **$0** |

No paid LLM APIs, no paid scraping/proxy services (e.g., SerpAPI, Apify, BrightData, Firecrawl), and no paid databases are used.

---

## 2. Documented Free-Tier & Access Limitations

1. **LLM Rate Limits & Quotas:**
   - **Gemini (`gemini-3.5-flash-lite`) Free Tier:** Subject to requests-per-minute (RPM, ~15 RPM) and daily request caps (RPD). `core/llm.py` enforces a 4.2-second minimum interval between Gemini calls and batches 8 crawled items per analysis prompt to stay within limits.
   - **Groq Free Tier:** Subject to tokens-per-minute (TPM) and daily token limits. Used automatically as failover with a 60-second cooldown when Gemini returns HTTP 429 / `RESOURCE_EXHAUSTED`.
   - **Privacy Note:** On Gemini's free tier, Google may review/use prompts for product improvement per its free-tier terms. Users should avoid uploading confidential production PII when running on free-tier LLM keys (the interview explicitly supports skipping confidential questions).
2. **Robots.txt & Public Access Restrictions:**
   - Signal Stack strictly honors `robots.txt` and never bypasses authentication, CAPTCHAs, Cloudflare challenges, or paywalls.
   - Some major platforms (e.g., `reddit.com` direct crawling, `news.google.com/rss` via `robots.txt`, LinkedIn, and certain review portals) disallow automated crawlers in `robots.txt` or return HTTP 403. When encountered, Signal Stack logs the block transparently and relies on permitted public search/RSS feeds (e.g., public site RSS feeds, Bing News RSS, HN Algolia API, and search snippets) without circumventing protections.
   - Bing News RSS terms restrict usage to personal/non-commercial RSS aggregation, and `ddgs` wraps public search engines subject to their respective service terms (permission in `robots.txt` is distinct from commercial API licensing). For commercial production deployment, these should be replaced with licensed news/search APIs. All production HTTP crawls enforce `robots.txt` (`check_robots=True`).
3. **Crawler, PDF & Corroboration Limitations:**
   - Full-article fetching is capped at `ARTICLE_FETCH_LIMIT = 3` articles per source per run with a 1.5-second per-domain delay to remain polite and complete runs promptly. Remaining feed entries still retain their feed title, summary, link, and publication date.
   - JavaScript-only SPAs that render no static HTML content yield minimal text via `httpx` + `trafilatura` (no headless browser farm is used to stay lightweight and free).
   - `pypdf` extracts embedded PDF text only (no OCR); scanned/image-only PDFs raise a clear user warning asking for OCR first.
   - Syndicated news articles republished verbatim across different domains may count as distinct domains in cross-domain corroboration.
4. **Free Hosting, Access & Scheduling:**
   - Free web services (e.g., Render free tier) sleep after inactivity, which would pause an in-process scheduler. Signal Stack mitigates this via GitHub Actions cron workflows (`.github/workflows/weekly.yml`, `monthly.yml`) writing directly to the shared PostgreSQL database (`REQUIRE_CLOUD_DB=true` fails fast if `DATABASE_URL` is unset), with `ENABLE_IN_PROCESS_SCHEDULER=false` and period-key locking to avoid duplicate runs.
   - GitHub Actions scheduled cron triggers are fixed UTC schedules (not per-company dynamic times), can experience 5–30 minute queue jitter, and may pause after 60 days of repository inactivity.
   - For public hosted deployments, set `APP_PASSWORD` (or `READ_ONLY_MODE=true`) to prevent unauthorized visitors from triggering LLM calls, modifying sources, or uploading files. Never upload confidential production PII under free-tier LLM keys.
