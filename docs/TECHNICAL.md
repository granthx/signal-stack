# Signal Stack — Technical Documentation

## 1. Architecture Overview

Signal Stack is a modular, framework-free Python intelligence pipeline backed by SQLAlchemy (SQLite locally, Neon/Supabase PostgreSQL in production), a FastAPI REST backend (`server.py`), and a zero-dependency Brutalist HTML/CSS/JS frontend (`frontend/`).

```text
[Company Setup] -> [Research: Site Crawl + Public Search] -> [Profile: Verified vs. Assumed]
        |                                                               |
        v                                                               v
[Adaptive 10-Q Interview] ------------------------------------> [Structured Profile]
                                                                        |
                                                                        v
[Internal Uploads: CSV/XLSX/PDF/TXT]     [Competitor & Source Discovery + Validator]
                \                                                       |
                 \                                                      v
                  +------------> [Polite Crawler & History DB] <--------+
                                          |
                                          v
                           [Analysis Engine + Quote Guard]
                                          |
                                          v
                     [6-Factor Ranker (3 Separate Measures)]
                                          |
                                          v
                   [10-Section Monday Brief + Source Appendix]
```

### Design Rationale: Intentionally Framework-Free
Rather than introducing LangChain or LangGraph, Signal Stack uses plain Python functions, Pydantic validation, and thin SDK calls (`google-genai` primary, `groq` fallback in `core/llm.py`).
- **Determinism & debuggability:** The workflow is a clear directed pipeline (`research -> interview -> discovery -> crawl -> analyse -> rank -> brief`), where explicit DB state (`db/models.py`, 12 normalized tables) acts as memory and audit trail.
- **Resilience on free tiers:** `core/llm.py` enforces per-provider client-side throttling (4.2s Gemini, 2.5s Groq), strict JSON parsing, retries, and automatic 60-second cooldown failover from Gemini (`gemini-3.5-flash-lite`) to Groq (`openai/gpt-oss-120b`) on HTTP 429 / 503 / quota exhaustion.

---

## 2. Company Understanding & Adaptive Interview

1. **Initial Research (`core/research.py`):** Crawls the homepage plus up to 7 prioritized internal pages (`about`, `services`, `pricing`, `blog`, etc.) respecting `robots.txt`, combined with targeted public web (`ddgs`) and news (`Bing News RSS`) searches.
2. **Fact vs. Assumption Separation:** Every extracted `ProfileFact` is tagged `verified` **only** if it cites a normalized URL that was actually fetched during the run; otherwise the code automatically downgrades it to `assumption`.
3. **Adaptive 10-Question Interview (`core/interview.py`):** Generates **one question at a time** conditioned on the current profile, research gaps, uncovered themes (across 10 founder-intelligence domains), and all previous Q&A.
   - Prevents repetition using fuzzy token-set similarity (`rapidfuzz`, threshold 85%).
   - Supports up to 3 contextual follow-ups when an answer opens a high-value thread, skipping confidential questions, and post-interview editing (which bumps `company.context_version`).

---

## 3. Intelligent Source Discovery & Justification

Nothing is hard-coded for any company or industry (`core/discovery.py` + `core/validator.py`).

1. **Grounded Competitor Discovery (5–10 profiles):** Queries web search (`"<company>" alternatives`, `"<company>" vs`, `top <industry> companies <geography>`), passes results to the LLM to propose direct competitors and substitutes, and **verifies every candidate** by fetching its website (with official-site search fallback). Unverified candidates are discarded.
2. **Four Signal Stack Categories:**
   - **Customers:** Problem-focused community/review search queries (`site:reddit.com <problem>`, review portals, HN for technical buyers, customer-problem news queries) — capturing actual customer language rather than mere brand mentions.
   - **Competitors:** Automatically pairs each verified competitor with its website/blog (auto-detecting RSS/Atom feeds) and a disambiguated news query.
   - **Market:** Official regulator/government newsrooms, industry media feeds, and focused policy/economic news queries.
   - **Internal:** Upload channel for CSV, Excel, PDF, and TXT documents (`core/internal.py`), which computes exact aggregate counts (e.g., recurring lost-deal reasons) before chunking for analysis.
3. **Source Validation (`core/validator.py`):** Every candidate is checked live for `robots.txt` compliance, HTTP liveness, RSS/Atom autodiscovery, recency of newest item, and domain credibility (`.gov`/`.edu`/regulator = 0.95, established media/company = 0.70, community/forums = 0.50). Each source carries a stored justification (`reason`) and starts as `pending` until approved by the user.
4. **Business Context Reassessment:** When business context changes, `reassess_after_context_change()` increments `context_version`, re-evaluates every active source (keep vs. remove with reason), identifies coverage gaps, validates new candidate sources, and logs a diff report in `audits`.

---

## 4. Crawling, Change Detection & Compliance

`core/web.py` and `core/crawler.py` implement a polite, auditable monitoring layer:
- **Compliance:** Checks `urllib.robotparser` before every HTTP request, sends an explicit `SignalStackBot/1.0` User-Agent, enforces a per-domain delay (`CRAWL_DELAY_SECONDS=1.5`), and never bypasses authentication, paywalls, or anti-bot gates. Sources disallowed by `robots.txt` are recorded as rejected/errored rather than bypassed.
- **Multi-format Fetchers:** RSS/Atom (`feedparser` with `If-None-Match` / `If-Modified-Since` conditional GETs), HTML page monitoring (`trafilatura` content extraction + article link discovery), News RSS, Hacker News Algolia API, and web search.
- **Change Detection & Deduplication:** URLs are normalized (stripping UTM/tracking parameters). Each collected item stores a SHA-256 `content_hash`, `published_at`, and `discovered_at`. HTML pages track `page_hash` and store new `version` records when content changes. Cross-source duplicates are flagged via exact `content_hash` match or ≥92% fuzzy title match (`duplicate_of`), keeping full crawl history in `raw_items` and `job_runs`.

---

## 5. Intelligence Analysis & Anti-Fabrication Guards

`core/analysis.py` processes un-analyzed, non-duplicate items in batches of 8 (conserving free-tier LLM quota) against the company's structured profile.

### Guards That Reduce Fabrication Risk
1. **Strict Item-ID Binding:** Any signal referencing an `item_id` not present in the input batch is dropped.
2. **Exact Verbatim Evidence-Quote Verification:** The model must return an `evidence_quote` copied verbatim from the item text. `quote_in_text()` checks exact normalized substring containment (min 15 chars, zero fuzzy tolerance so altered numbers like `29%` → `92%` or inserted negations are rejected). If the quote does not match verbatim, `evidence_verified` is set to `False`, evidence strength receives a 0.8× penalty, and the field is replaced with the raw collected snippet labelled explicitly as a raw source snippet. The same rule guards `customer_language`.
3. **Date Grounding & Undated Handling:** Publication dates come from source metadata (`raw_items.published_at`) whenever available, never overridden by LLM guesses. Undated community/search items are explicitly labelled *"date unknown"*, capped at recency `0.25`, and excluded from "this week" claims.
4. **Evidence vs. Interpretation Separation:** `what_happened` and `evidence_quote` (what the source states) are stored and rendered separately from `why_it_matters`, `sentiment`, `alternatives_considered`, and `suggested_action` (strategic interpretation).
5. **Brief Grounding (`core/brief.py`):** During Monday Brief synthesis, the LLM may only reference existing `signal_id`s. Every quote, link, date, verification badge, and Section 10 Source Appendix row is rendered deterministically from the database. Section 2 separates recurring customer themes (≥2 reports) from single-source observations. Empty categories explicitly report *"No material developments detected this period."*

---

## 6. Intelligence Ranking

`core/ranking.py` uses a deterministic composite formula over both objective provenance metrics and LLM-assessed strategic ratings, keeping **three separate trust measures**:
1. **Source Reliability (`0–1`):** Blended from domain authority (60%) and LLM contextual credibility (40%).
2. **Evidence Strength (`0–1`):** Computed with zero LLM input — derived from verification class (`primary_official=1.0`, `primary_company=0.9`, `primary_publisher=0.8`, `user_provided=0.8`, `reported_media=0.7`, `community_single_source=0.4`), penalized by 0.8× if verbatim quote verification failed, and boosted by +0.1 per corroborating independent domain within 14 days (capped at 1.0). *(Known limitation: syndicated copies hosted on separate domains may count as distinct domains.)*
3. **Strategic Relevance (`1–5`):** Model-assessed against the company's profile, segments, and priorities (alongside impact and urgency, representing 60% of the composite weight).

Composite priority score (`0–100`):

$$\text{score} = 100 \times \left(0.25 R + 0.20 I + 0.15 U + 0.15 (C_{\text{rel}} \cdot E_{\text{str}}) + 0.10 \cdot \text{Rec} + 0.15 N\right)$$

where $\text{Rec} = e^{-\text{days}/14}$ (14-day time constant, ~9.7-day half-life; capped at `0.25` when publication date is unknown), and $N \in [0,1]$ is a smooth continuous novelty ramp ($1.0$ for similarity $\le 40\%$, linearly decreasing to $0.0$ at $100\%$) against signals from the prior 60 days. Non-material general news receives a 0.4× penalty. Every signal stores a human-readable `why_ranked` explanation.

---

## 7. Automation, Source Health & Reliability

Two independent automated processes (`core/jobs.py`, `jobs/__main__.py`):
- **Weekly Intelligence Brief:** Runs approved source crawls (honouring configurable `source_refresh_days` cooldowns) → deduplication/change detection → analysis → ranking → brief generation & persistence.
- **Monthly Signal Stack Audit (`core/audit.py`):** Re-validates active sources for dead/unreachable URLs, detects duplicate sources (URL similarity or ≥60% duplicate item yield), flags inactive sources (stale dated >30d or empty undated) and low/declining relevance (zero-yield noise ≥5 items or >0.75 rolling drop), discovers new candidate sources, and saves a monthly health report.

**Dual Scheduling with Duplicate-Run Protection:**
- **In-process APScheduler** inside the FastAPI server lifespan (`ENABLE_IN_PROCESS_SCHEDULER=true` locally; set `false` in production when delegating solely to GitHub Actions), supporting per-company briefing schedule, timezone, `source_refresh_days`, and `monthly_audit_enabled` toggle.
- **GitHub Actions Cron** (`.github/workflows/weekly.yml`, `monthly.yml`) running `python -m jobs weekly|monthly` with `REQUIRE_CLOUD_DB=true` (fails fast if `DATABASE_URL` is missing instead of writing to ephemeral SQLite).
- **Period-Key Locking & Failure Visibility:** Scheduled runs check `(company_id, job_type, period_key)` to prevent duplicate runs in the same period. Every run logs status and errors to `job_runs`; failed runs trigger a red dashboard banner (`failure_banner()`). Optional `APP_PASSWORD` / `READ_ONLY_MODE` protects public deployments.
