# Signal Stack — Complete Project Deep Dive & Engineering Reference

> **Purpose of this document:** A complete, in-depth technical and conceptual reference covering everything in the **Signal Stack** project — how every requirement from the EDXSO AI Engineer Intern Assignment 1 specification was translated into code, how every pipeline stage works, every mathematical equation and threshold, every file and function, how Python integrates the full stack without heavy agent frameworks, and what real-world results and edge cases were verified.
>
> *(Note: For the concise ≤5-page submission deliverable, see [TECHNICAL.md](TECHNICAL.md). This deep dive is your comprehensive reference for understanding, presenting, defending, and extending the entire system.)*

---

## Table of Contents

1. [Project Context & Problem Statement](#1-project-context--problem-statement)
2. [Assignment-to-Implementation Traceability Matrix](#2-assignment-to-implementation-traceability-matrix)
3. [Languages, Technical Stack & Framework-Free Design](#3-languages-technical-stack--framework-free-design)
4. [End-to-End System Architecture & Data Flow](#4-end-to-end-system-architecture--data-flow)
5. [Database Architecture (All 12 Tables)](#5-database-architecture-all-12-tables)
6. [Complete Mathematical Equations, Scoring Models & Thresholds](#6-complete-mathematical-equations-scoring-models--thresholds)
7. [Anti-Fabrication & Grounding Architecture](#7-anti-fabrication--grounding-architecture)
8. [File-by-File & Function-by-Function Code Walkthrough](#8-file-by-file--function-by-function-code-walkthrough)
9. [Automation, Scheduling & Reliability](#9-automation-scheduling--reliability)
10. [Live Demonstration Results & Verification Summary](#10-live-demonstration-results--verification-summary)
11. [Deployment & Testing Reference](#11-deployment--testing-reference)

---

## 1. Project Context & Problem Statement

Founders and CEOs operate in continuously shifting markets: customer pain points surface on forums, competitors launch products or change pricing, regulators issue policy updates, and internal CRM/support logs reveal hidden deal-loss patterns. Most teams track this ad hoc through newsletters, tabs, and manual searches — with no structured intelligence layer connecting **verified external/internal evidence** to **concrete weekly business decisions**.

**Signal Stack** solves this end-to-end for *any* company (zero hard-coding):
1. Accepts a **company name + website URL**.
2. Researches the company's website and public web/news footprint, separating **verified facts** (with exact fetched URLs) from **assumptions**.
3. Conducts an **adaptive 10-question founder interview** (one question at a time, memory of all prior answers, contextual follow-ups, confidential skip, later editability).
4. Discovers and verifies **5–10 competitors/substitutes** and builds a justified **4-category Signal Stack** (*Customers*, *Competitors*, *Market*, *Internal*), validating every source live (`robots.txt`, HTTP liveness, RSS autodiscovery, recency, credibility).
5. Continuously monitors approved sources via a **polite crawler** with URL normalization, SHA-256 content hashing, change versioning, and fuzzy deduplication — plus **internal file ingestion** (CSV, Excel, PDF, TXT).
6. Runs a **batched Intelligence Analysis Engine** with strict **anti-fabrication guards** (verbatim quote matching against collected text) and separates *evidence* from *strategic interpretation*.
7. Ranks every signal via a transparent **6-factor mathematical model** that maintains three separate trust measures (*source reliability*, *evidence strength*, *strategic relevance*) and generates a plain-English ranking explanation.
8. Synthesizes an executive **10-section Monday Morning Brief** with clickable Source Appendix citations, action tracking, and Markdown/email-ready HTML export.
9. Runs two independent automated processes — **Weekly Intelligence Brief** and **Monthly Signal Stack Audit** — via both in-process `APScheduler` and cloud `GitHub Actions` cron, with dashboard failure visibility.

---

## 2. Assignment-to-Implementation Traceability Matrix

### 2.1 Requirement Mapping (§1–§16 & Final Test)

| Assignment Section | Requirement | Implemented In | How It Works |
|---|---|---|---|
| **§2 / §9** Company Setup | Enter company name + website | [ui/pages.py](../ui/pages.py) (`page_setup`), [db/models.py](../db/models.py) (`Company`) | Creates `Company` row, triggers `run_research`, updates APScheduler jobs |
| **§2** Initial Research | Research site & public context; separate verified facts vs. assumptions | [core/research.py](../core/research.py) (`crawl_company_site`, `public_search`, `run_research`) | Crawls up to 8 key pages + 4 DDG queries + Bing News RSS; downgrades any fact lacking a fetched URL to `assumption` |
| **§3** Adaptive AI Interview | 10 tailored Qs, 1 at a time, memory, follow-ups, no repeats, confidential skip, editable later | [core/interview.py](../core/interview.py) (`next_question`, `answer`, `skip`, `edit_answer`, `build_structured_profile`) | Covers 10 strategic themes + up to 3 follow-ups; `rapidfuzz` > 85% anti-repetition; edits bump `context_version` |
| **§4A** Customers | Problem-focused discussions, complaints, unmet needs, customer language | [core/discovery.py](../core/discovery.py), [core/analysis.py](../core/analysis.py) | Discovers problem-space `web_search` (`site:reddit.com`, `site:quora.com`, review portals) + news/HN; extracts verbatim `customer_language` |
| **§4B** Competitors | 5–10 verified competitors/substitutes; track launches, pricing, positioning | [core/discovery.py](../core/discovery.py) (`discover_competitors`, `_verify_competitor`) | Web-search grounded candidates verified live via HTTP fetch / official-site search; paired with news + blog/website sources |
| **§4C** Market | Regulatory, policy, economic, tech developments; separate general news from material | [core/discovery.py](../core/discovery.py), [core/analysis.py](../core/analysis.py) | Official regulator feeds (e.g., `gov.uk`), industry publications, policy queries; `material=True/False` filter |
| **§4D** Internal Intelligence | CSV, Excel, PDF, TXT uploads; recurring objections, lost deals, product requests | [core/internal.py](../core/internal.py) (`parse_file`, `_table_to_text`, `ingest`) | Computes exact column frequency counts before chunking into 2,500-char `RawItem`s for analysis |
| **§5** Source Validation & Monitoring | Specific, recent, credible, justified; robots.txt, rate limits, change detection, dedupe, history | [core/validator.py](../core/validator.py), [core/web.py](../core/web.py), [core/crawler.py](../core/crawler.py) | Live validation + `robots.txt` check + 1.5s per-domain delay + ETag/Last-Modified + SHA-256 + page versioning + 92% title dedupe |
| **§6** Intelligence Analysis | What, when, source, verified, why it matters, area, opp/threat/neutral, urgency, action | [core/analysis.py](../core/analysis.py) (`analyze_company`, `quote_in_text`, `verification_status`) | Batches of 8 items; verifies `item_id` and verbatim `evidence_quote`; separates evidence from interpretation |
| **§7** Monday Morning Brief | All 10 required sections; ≥3 opportunities; honest empty-category handling; Source Appendix | [core/brief.py](../core/brief.py) (`generate_brief`, `to_html`) | Deterministic DB-rendered quotes/links/appendix; LLM synthesizes only over existing `signal_id`s; Markdown + HTML export |
| **§8** Intelligence Ranking | 6 ranking factors + explanation + 3 separate trust measures | [core/ranking.py](../core/ranking.py) (`rank_company`) | Keeps `source_reliability`, `evidence_strength`, and `relevance` separate; never treats AI score as proof of truth |
| **§9** Dashboard | All 8 views (Setup, Profile, Interview, Stack, Sources, Feed, Brief, Settings) | [app.py](../app.py), [ui/pages.py](../ui/pages.py) | Multi-page Streamlit app with filters, action status editor, profile updates, and red failure banner |
| **§10** Automation | Weekly brief + Monthly source-health audit + manual trigger + failed-run visibility | [core/jobs.py](../core/jobs.py), [core/audit.py](../core/audit.py), [jobs/__main__.py](../jobs/__main__.py), `.github/workflows/*.yml` | Dual scheduling (APScheduler + GitHub Actions cron); every run logged in `job_runs` |
| **§11–§13** Demo & Stress Test | MeetUniversity + 2 other industries + context change + minimum targets | [scripts/run_live_demos.py](../scripts/run_live_demos.py), [scripts/export_evidence.py](../scripts/export_evidence.py), [TEST_EVIDENCE.md](TEST_EVIDENCE.md) | MeetUniversity (22 sources, 132 records), Zerodha (117 records), Freshworks (165 records) = **414 total records** |
| **§14 / §16** Cost & Docs | $0 free stack, schema, docs ≤5 pages, cost statement, test evidence | [TECHNICAL.md](TECHNICAL.md), [COST.md](COST.md), [TEST_EVIDENCE.md](TEST_EVIDENCE.md), [db/schema.sql](../db/schema.sql), [README.md](../README.md) | 100% free open-source + free tiers; verified 0 leaked secrets |

### 2.2 Guardrails Against All 10 Automatic Failure Conditions (§15)

| Automatic Failure Condition | Explicit Architectural Safeguard |
|---|---|
| Static news aggregator | Every signal is analyzed against the company's structured profile (`why_it_matters`, `business_area`, `suggested_action`) and filtered by `material=True/False` |
| Same interview questions | One-at-a-time prompt conditioned on live crawled profile + research gaps + prior Q&A + 85% fuzzy repetition rejection; proven side-by-side in [TEST_EVIDENCE.md](TEST_EVIDENCE.md) |
| Hard-coded competitor lists | Zero company/competitor names in `core/`; competitors come from live web search + LLM + HTTP/search verification |
| No actual source crawling | Real HTTP/RSS/HTML/News/HN/search crawling in `core/crawler.py` with stored `raw_items`, `content_hash`, and `crawl` `JobRun` logs |
| No evidence links | Every signal binds via foreign key `Signal.item_id -> RawItem.id`; brief Appendix renders real `RawItem.url` directly from the database |
| Fabricated developments | 3-layer guard: (1) `ProfileFact` verified-URL check, (2) `Signal` `item_id` + verbatim `quote_in_text()` check (≥90%), (3) `Brief` `valid_ids()` check |
| Generic AI recommendations | Prompts inject full structured company profile (segments, products, geographies, priorities); every action binds to cited `signal_ids` |
| Only summarizes without implications | Distinct `what_happened` + `evidence_quote` (fact) vs. `why_it_matters` + `suggested_action` (business implication) |
| No working scheduler | Working `APScheduler` (`core/jobs.py`) + CLI (`python -m jobs weekly|monthly|daemon`) + GitHub Actions cron (`.github/workflows/weekly.yml`, `monthly.yml`) |
| UI mockup without backend | All 8 pages read/write live SQLAlchemy models and execute real pipeline functions |

---

## 3. Languages, Technical Stack & Framework-Free Design

### 3.1 Languages & Formats Integrated

| Language / Format | Where Used | Role |
|---|---|---|
| **Python 3.13** (compatible 3.11+) | `app.py`, `core/`, `db/`, `ui/`, `jobs/`, `scripts/`, `tests/` | Primary language powering the entire backend pipeline, crawler, LLM orchestration, math/ranking, scheduler, and Streamlit frontend |
| **SQL (SQLite & PostgreSQL DDL)** | `db/schema.sql`, SQLAlchemy ORM (`db/models.py`) | Relational persistence across 12 normalized tables with foreign keys, JSON columns, and indexes |
| **HTML5 / CSS3** | `core/brief.py` (`to_html`), `core/web.py` (HTML parsing) | Email-ready formatted executive report export + parsing raw crawled web pages |
| **XML / RSS / Atom** | `core/web.py`, `core/validator.py`, `core/crawler.py` | Consuming regulator feeds (e.g., `gov.uk` Atom feeds), company blog RSS, and Bing News RSS |
| **JSON** | LLM I/O (`core/llm.py`), DB JSON columns (`research`, `settings`, `validation`, `stats`, `data`) | Strict machine-readable structured contracts between Python and LLMs + flexible metadata storage |
| **YAML** | `.github/workflows/weekly.yml`, `.github/workflows/monthly.yml` | Cloud cron automation workflows on GitHub Actions |
| **Markdown** | `core/brief.py`, `core/audit.py`, `core/discovery.py`, `docs/`, `samples/` | Native format for Monday Morning Briefs, audit/context-change reports, and documentation |

### 3.2 Complete Python Library Stack (`requirements.txt`)

| Category | Library | Exact Responsibility in Signal Stack |
|---|---|---|
| **Web Backend & UI** | `fastapi`, `uvicorn`, `python-multipart`, Vanilla HTML/CSS/JS (`frontend/`) | FastAPI REST API + APScheduler lifespan + zero-dependency Brutalist Web Design SPA (`#FFFFFF`/`#000000`/`#FF0000`/`#0000FF`/`#FFFF00`, `Courier New`, 4px solid borders, 0px corners, zero emojis) |
| **Database ORM & Drivers** | `sqlalchemy >= 2.0`, `psycopg2-binary >= 2.9` | Dialect-agnostic ORM running identically on local SQLite and cloud PostgreSQL (Neon/Supabase) |
| **LLM SDKs** | `google-genai >= 1.0`, `groq >= 0.11`, `pydantic >= 2.7` | Direct SDK calls to Gemini (`gemini-3.5-flash-lite`) and Groq (`openai/gpt-oss-120b`) with optional Pydantic schema validation |
| **HTTP & Crawling** | `httpx >= 0.27`, `trafilatura >= 1.12`, `lxml >= 5.0`, `feedparser >= 6.0` | Polite HTTP client, boilerplate-free article text/date extraction, RSS/Atom parsing, plus stdlib `urllib.robotparser` |
| **Free Web Search** | `ddgs >= 9.0` | Keyless metasearch powering initial public research, competitor grounding, and community (`site:reddit.com`/`quora.com`) monitoring |
| **String Matching / NLP** | `rapidfuzz >= 3.9` | Fast C++-backed Levenshtein/token-set fuzzy matching for deduplication, quote verification, corroboration, and novelty |
| **Internal File Ingestion** | `pandas >= 2.2`, `openpyxl >= 3.1`, `pypdf >= 4.0` | Parsing uploaded CSV, Excel (`.xlsx`/`.xls`), and PDF documents + computing exact frequency tables |
| **Scheduling & Export** | `apscheduler >= 3.10`, `markdown >= 3.6`, `python-dotenv >= 1.0`, `tenacity >= 8.2` | In-process cron scheduler, Markdown → HTML report rendering, `.env` configuration |

### 3.3 Why Intentionally Framework-Free (No LangChain / LangGraph)?

This was a deliberate architectural decision:
1. **Deterministic Directed Pipeline:** Signal Stack is a well-defined linear/staged pipeline (`Research → Interview → Discovery → Validation → Crawl → Analysis → Ranking → Brief`), not an open-ended autonomous loop. Plain Python functions are simpler, faster to debug, and completely transparent.
2. **Database as State & Memory:** Interview memory, historical crawls, and context versions live in relational SQL tables (`interview_qa`, `profile_facts`, `raw_items`, `signals`), eliminating ephemeral in-memory framework wrappers.
3. **Full Control Over Free-Tier Failover:** Our 136-line [core/llm.py](../core/llm.py) gives exact control over per-provider RPM throttling, JSON extraction fallback, and 60-second automatic failover from Gemini to Groq on `429`/`503` errors — zero abstraction bloat or breaking version churn.
4. **Zero Heavy Vector DB Overhead:** At company-monitoring scale (hundreds to low thousands of signals per 60-day window), `rapidfuzz.fuzz.token_set_ratio` runs in milliseconds in pure RAM with zero GPU/embedding server dependency.

### 3.4 How Python Integrates Every Layer

Python acts as the single unified runtime across the entire system:
- **Entry Point 1 (Interactive Web App):** `python server.py` (or `uvicorn server:app --port 8000`) initializes SQLAlchemy (`init_db()`), starts a background `APScheduler` inside the FastAPI lifespan (when `ENABLE_IN_PROCESS_SCHEDULER=true`), serves the REST API (`/api/...`) calling `core/`, and hosts the Brutalist HTML/CSS/JS SPA (`frontend/`).
- **Entry Point 2 (Headless Automation CLI):** `python -m jobs weekly|monthly|daemon` invokes the exact same `core/jobs.py` functions and SQLAlchemy `engine` — used both locally and inside GitHub Actions runners.
- **Configuration (`core/config.py`):** `_secret(name, default)` reads from environment variables / `.env`.

---

## 4. End-to-End System Architecture & Data Flow

```mermaid
flowchart TD
    subgraph Setup ["1. Company Understanding"]
        U1["Founder enters Name + URL"] --> R1["core/research.py<br/>Site crawl (<=8 pages) + DDG + Bing News"]
        R1 --> LLM1["core/llm.py<br/>Gemini primary / Groq fallback"]
        LLM1 --> P1["ProfileFacts DB<br/>Verified (URL checked) vs Assumptions"]
        P1 --> I1["core/interview.py<br/>Adaptive 10 Qs + <=3 follow-ups"]
        I1 --> P2["Structured Founder Profile"]
    end

    subgraph Stack ["2. Signal Stack Construction"]
        P2 --> D1["core/discovery.py<br/>Search-grounded Competitors (5-10)<br/>+ Customer & Market Sources"]
        D1 --> V1["core/validator.py<br/>robots.txt, HTTP 200, RSS detect,<br/>Recency, Credibility"]
        V1 --> SM["Source Manager<br/>Approve / Reject / Add / Remove"]
    end

    subgraph Monitor ["3. Monitoring & Ingestion"]
        SM --> CR["core/crawler.py<br/>RSS, HTML, News RSS, HN, Web Search<br/>1.5s delay, SHA-256, Dedupe, Versioning"]
        UP["CSV / Excel / PDF / TXT<br/>core/internal.py"] --> RAW
        CR --> RAW[("raw_items DB")]
    end

    subgraph Intel ["4. Analysis, Ranking & Briefing"]
        RAW --> AN["core/analysis.py<br/>Batches of 8 + Verbatim Quote Guard"]
        AN --> RK["core/ranking.py<br/>6-Factor Formula + 3 Separate Measures"]
        RK --> SIG[("signals DB")]
        SIG --> BR["core/brief.py<br/>10-Section Brief + Source Appendix<br/>Markdown + HTML Export"]
    end

    subgraph Auto ["5. Automation & Health"]
        SCH["APScheduler + GitHub Actions<br/>core/jobs.py / jobs/__main__.py"] --> CR
        SCH --> AUD["core/audit.py<br/>Monthly Source-Health Audit"]
        CC["Business Context Change"] --> D2["reassess_after_context_change()<br/>Keep / Remove / Add Diff"]
    end
```

### Company Lifecycle Stage Machine (`Company.stage`)

Every company progresses through 5 tracked stages reflected in the sidebar progress bar:
1. `created` → Company row inserted (`name`, `url`).
2. `researched` → `run_research()` completes initial website crawl + public search + verified/assumed facts.
3. `interviewed` → `build_structured_profile()` converts completed interview answers into `status="founder"` facts.
4. `stacked` → `build_signal_stack()` discovers & validates competitors and all 4 source categories.
5. `monitored` → `crawl_company()` completes at least one crawl run.

---

## 5. Database Architecture (All 12 Tables)

Defined in [db/models.py](../db/models.py) and exported as SQL DDL in [db/schema.sql](../db/schema.sql). Uses SQLAlchemy 2.0 `DeclarativeBase` with `SessionLocal = sessionmaker(bind=engine, expire_on_commit=False)` so returned ORM instances remain readable after session closure, and `pool_pre_ping=True` for reliable cloud Postgres connections.

```mermaid
erDiagram
    companies ||--o{ profile_facts : has
    companies ||--o{ interview_qa : conducts
    companies ||--o{ competitors : tracks
    companies ||--o{ sources : monitors
    companies ||--o{ job_runs : logs
    companies ||--o{ raw_items : collects
    companies ||--o{ signals : derives
    companies ||--o{ briefs : generates
    companies ||--o{ actions : tracks
    companies ||--o{ audits : records
    companies ||--o{ internal_docs : ingests
    sources ||--o{ raw_items : yields
    raw_items ||--o{ signals : produces
    briefs ||--o{ actions : recommends
```

| # | Table | Key Columns | Purpose |
|---|---|---|---|
| 1 | `companies` | `id`, `name`, `url`, `context_version`, `stage`, `research` (JSON), `settings` (JSON) | Root entity; tracks strategic context versions and per-company scheduler settings |
| 2 | `profile_facts` | `company_id`, `field`, `value`, `status` (`verified`/`assumption`/`founder`), `source_url` | Separates verified public facts, AI assumptions, and founder-stated facts |
| 3 | `interview_qa` | `company_id`, `q_no`, `theme`, `question`, `rationale`, `is_followup`, `answer`, `skipped`, `answered` | Persistent memory for the adaptive interview; supports skipping & editing |
| 4 | `competitors` | `company_id`, `name`, `url`, `kind` (`direct`/`substitute`), `description`, `why_relevant`, `evidence_url`, `verified` | Verified competitor & substitute profiles |
| 5 | `sources` | `company_id`, `category`, `type`, `name`, `url`, `reason`, `specificity`, `recency`, `credibility`, `status`, `discovered_by`, `validation` (JSON), `fail_count`, `items_total`, `newest_item_at`, `etag`, `last_modified`, `page_hash`, `refresh_days` | Full Signal Stack inventory, health metrics, refresh cooldowns, conditional-GET cache headers, and page hash for change detection |
| 6 | `job_runs` | `company_id`, `job_type`, `trigger` (`manual`/`scheduled`), `started_at`, `finished_at`, `status`, `stats` (JSON), `error` | Complete execution audit trail (including `period_key` duplicate-run locks) powering the dashboard failure banner and run history |
| 7 | `raw_items` | `company_id`, `source_id`, `crawl_run_id`, `category`, `url`, `url_norm`, `title`, `published_at`, `discovered_at`, `content_hash`, `text`, `snippet`, `duplicate_of`, `version`, `analyzed` | Immutable historical archive of every crawled document/chunk, deduplication pointers, and page versions |
| 8 | `signals` | `company_id`, `item_id`, `category`, `competitor_name`, `what_happened`, `happened_at`, `evidence_quote`, `evidence_verified`, `verification_status`, `why_it_matters`, `business_area`, `signal_type`, `sentiment`, `alternatives_considered`, `suggested_action`, `customer_language`, `relevance`, `impact`, `urgency`, `source_reliability`, `evidence_strength`, `recency`, `novelty`, `score`, `why_ranked`, `material` | Analyzed, evidence-verified, ranked intelligence records separating fact from interpretation |
| 9 | `briefs` | `company_id`, `job_run_id`, `period_start`, `period_end`, `markdown`, `data` (JSON) | Historical archive of generated Monday Morning Briefs |
| 10 | `actions` | `company_id`, `brief_id`, `text`, `reason`, `owner`, `priority`, `status` (`open`/`in_progress`/`done`) | Trackable executive actions extracted from each brief |
| 11 | `audits` | `company_id`, `kind` (`monthly`/`context_change`), `report_md`, `data` (JSON) | Monthly source-health audit reports and business context-change reassessment diffs |
| 12 | `internal_docs` | `company_id`, `filename`, `kind`, `label`, `uploaded_at`, `text` | Metadata and parsed text of uploaded CSV/Excel/PDF/TXT files |

---

## 6. Complete Mathematical Equations, Scoring Models & Thresholds

The scoring formulas are deterministic and auditable in Python; note that some inputs are LLM-assessed judgments (strategic relevance, impact, and urgency represent 60% of composite score weight, and source credibility blends 60% objective domain authority with 40% LLM contextual credibility).

### 6.1 Source Validation Scoring (`core/validator.py`)

#### A. Base Domain Credibility ($C_{\text{dom}}$)
$$
C_{\text{dom}}(\text{url}) = \begin{cases}
0.95 & \text{if } \text{domain} = \text{gov.uk} \text{ or ends with } \{.gov, .gov.uk, .gov.in, .nic.in, .gc.ca, .gov.au, .europa.eu, .edu, .ac.uk, .int\} \\
0.50 & \text{if } \text{domain} \in \{\text{reddit, quora, news.ycombinator, stackexchange, trustpilot, g2, capterra, glassdoor, ...}\} \\
0.70 & \text{otherwise (established publishers, company sites, news feeds)}
\end{cases}
$$

#### B. Blended Source Credibility ($C_{\text{src}}$)
Blends objective domain authority (60%) with the LLM's contextual credibility assessment (40%):
$$
C_{\text{src}} = \operatorname{round}\!\left(0.60 \cdot C_{\text{dom}} + 0.40 \cdot C_{\text{llm}},\; 2\right)
$$

#### C. Source Recency Step Function ($\text{Rec}_{\text{src}}$)
Given $d = (\text{now} - t_{\text{newest}}).\text{days}$:
$$
\text{Rec}_{\text{src}}(d) = \begin{cases}
1.0 & d \le 7 \\
0.8 & 7 < d \le 30 \\
0.5 & 30 < d \le 90 \\
0.2 & d > 90 \\
0.4 & \text{if } t_{\text{newest}} \text{ is unknown}
\end{cases}
$$

#### D. Source Recommendation Gate
A discovered source is flagged `recommended = True` if and only if:
$$
\text{ok} \;\land\; \left(S_{\text{spec}} \ge 0.50\right) \;\land\; \left(C_{\text{src}} \ge 0.45\right) \;\land\; \left(\text{Rec}_{\text{src}} \ge 0.40 \;\lor\; \text{type} = \text{web\_search}\right)
$$

---

### 6.2 Signal Ranking Model (`core/ranking.py`)

Requirement §8 explicitly mandates maintaining **separate measures** for *source reliability*, *evidence strength*, and *strategic relevance*, and never treating an AI confidence score as proof that an event occurred.

#### Measure 1 — Source Reliability ($C_{\text{rel}} \in [0, 1]$)
Taken directly from the source's validated credibility score ($60\%$ objective domain authority $+ 40\%$ LLM contextual credibility; default $0.50$):
$$
C_{\text{rel}} = C_{\text{src}} \quad (\text{default } 0.50)
$$

#### Measure 2 — Evidence Strength ($E_{\text{str}} \in [0, 1]$)
Computed with **zero LLM input** — purely from provenance class, exact verbatim quote verification, and independent multi-domain corroboration *(note: source reliability $C_{\text{rel}}$ does include a 40% model-rated component before combining into the final score; also note that syndicated wire copies on distinct domains can count as separate domains)*:

1. **Base verification provenance ($E_{\text{base}}$):**
   | `verification_status` | $E_{\text{base}}$ |
   |---|---|
   | `primary_official` (`.gov`, `gov.uk`, `.edu`, etc.) | `1.00` |
   | `primary_company` (competitor's own RSS/HTML) | `0.90` |
   | `primary_publisher` (direct publisher RSS/HTML) | `0.80` |
   | `user_provided` (internal uploads) | `0.80` |
   | `reported_media` (news aggregation) | `0.70` |
   | `community_single_source` (Reddit/Quora/HN search) | `0.40` |
   | `unverified` | `0.30` |

2. **Verbatim quote penalty:**
   $$
   E_1 = \begin{cases} E_{\text{base}} & \text{if } \text{evidence\_verified} = \text{True} \\ 0.80 \cdot E_{\text{base}} & \text{if } \text{evidence\_verified} = \text{False} \end{cases}
   $$

3. **Independent cross-domain corroboration boost:**
   Let $k$ be the number of distinct external domains ($\text{domain}(u_j) \ne \text{domain}(u_i)$) that reported a material signal within $\pm 14$ days with `fuzz.token_set_ratio` $\ge 72$:
   $$
   E_{\text{str}} = \min\!\left(1.0,\; E_1 + 0.10 \cdot k\right)
   $$

#### Measure 3 — Strategic Relevance, Impact & Urgency (Normalized to $[0, 1]$)
Raw 1–5 model-rated integers ($r, i, u \in [1, 5]$, representing 60% of composite weight) are linearly normalized via:
$$
\operatorname{norm}(x) = \frac{\operatorname{clip}(x, 1, 5) - 1}{4} \in [0, 1]
$$
giving $R = \operatorname{norm}(r)$, $I = \operatorname{norm}(i)$, and $U = \operatorname{norm}(u)$.

#### Factor 4 — Combined Credibility ($C_{\text{eff}}$)
Multiplicative combination ensures a high-reliability source with unverified/weak evidence (or vice versa) cannot artificially dominate:
$$
C_{\text{eff}} = C_{\text{rel}} \cdot E_{\text{str}} \in [0, 1]
$$

#### Factor 5 — Exponential Recency Decay ($\text{Rec}$)
With a **14-day time constant** ($\tau = 14$ days, corresponding to a half-life of $14 \ln 2 \approx 9.7$ days) and age $d = \max(0, (\text{now} - t_{\text{event}}).\text{days})$:
$$
\text{Rec} = \begin{cases}
e^{-d / 14} & \text{if publication/event date is known} \\
0.25 & \text{if publication date is unknown (prevents undated posts from scoring as "today")}
\end{cases}
$$
- $d = 0$ days → $1.00$
- $d = 7$ days → $0.61$
- $d = 9.7$ days → $0.50$ (half-life)
- $d = 14$ days → $0.37$
- $d = 30$ days → $0.12$

#### Factor 6 — Smooth 60-Day Novelty Score ($N \in [0, 1]$)
Comparing each signal against all previously seen signals for the same company within the prior 60 days via a continuous piecewise-linear ramp (no discontinuity at 50%):
$$
s_{\max} = \max_{p \in \text{prev}_{60\text{d}}} \text{token\_set\_ratio}(\text{what}_p, \text{what}_i)
$$
$$
N = \begin{cases}
1.00 & \text{if } s_{\max} \le 40 \\
\max\!\left(0,\; 1 - \dfrac{s_{\max} - 40}{60}\right) & \text{if } s_{\max} > 40
\end{cases}
$$

#### Final Composite Priority Score ($\text{Score} \in [0, 100]$)
Weights sum strictly to $1.00$ ($0.25 + 0.20 + 0.15 + 0.15 + 0.10 + 0.15 = 1.00$):
$$
\text{Score}_{\text{raw}} = 0.25 R + 0.20 I + 0.15 U + 0.15 (C_{\text{rel}} \cdot E_{\text{str}}) + 0.10 \cdot \text{Rec} + 0.15 N
$$
$$
\text{Score} = \begin{cases}
100 \cdot \text{Score}_{\text{raw}} & \text{if } \text{material} = \text{True} \\
40 \cdot \text{Score}_{\text{raw}} & \text{if } \text{material} = \text{False} \quad (\text{0.4}\times\text{ general-news penalty})
\end{cases}
$$

#### Worked Numerical Example (Quote-Verified Signal `S3` — UK Home Office SELT Update on `gov.uk`)
- Strategic relevance $r = 4 \Rightarrow R = 0.75$; Impact $i = 3 \Rightarrow I = 0.50$; Urgency $u = 3 \Rightarrow U = 0.50$.
- Source reliability $C_{\text{rel}} = 0.82$ (blended `gov.uk` authority).
- Primary official provenance $E_{\text{base}} = 1.00$, exact verbatim quote verified (`evidence_verified = True` → no $0.80\times$ raw-snippet penalty) $\Rightarrow E_{\text{str}} = 1.00 \Rightarrow C_{\text{eff}} = 0.82 \times 1.00 = 0.82$.
- Age $d = 0$ days $\Rightarrow \text{Rec} = e^{0} = 1.00$.
- First coverage of event $\Rightarrow N = 1.00$.
- $\text{Score} = 100 \times (0.25(0.75) + 0.20(0.50) + 0.15(0.50) + 0.15(0.82) + 0.10(1.0) + 0.15(1.0)) = 100 \times 0.7355 \approx \mathbf{73.6}$ (displayed as `74`).
*(If a signal fails the verbatim quote check — e.g., when a model paraphrases — it receives the $0.80\times$ evidence penalty and falls back to the raw collected snippet labelled explicitly as `raw source snippet`.)*

---

### 6.3 Similarity, Deduplication & Hashing Thresholds Summary

| Mechanism | Algorithm / Metric | Threshold | File |
|---|---|---|---|
| Exact content change / dedupe | SHA-256 hex digest (`hashlib.sha256`) | Exact match | `core/web.py`, `core/crawler.py` |
| URL canonicalization | Strip `www.`, trailing `/`, and 10 tracking params (`utm_*`, `fbclid`, `gclid`, `ref`, `ocid`, `cvid`) | Exact match | `core/web.py` |
| Interview anti-repetition | `rapidfuzz.fuzz.token_set_ratio` | `> 85` triggers re-generation | `core/interview.py` |
| Cross-source item dedupe | `rapidfuzz.fuzz.token_set_ratio` on titles (45-day window) | `>= 92` marks `duplicate_of` | `core/crawler.py` |
| Verbatim quote verification | Exact normalized substring match (`q in t`) | Exact substring (min 15 chars; rejects altered numbers/negations) | `core/analysis.py` |
| Cross-domain corroboration | `rapidfuzz.fuzz.token_set_ratio` on `what_happened` (±14 days) | `>= 72` | `core/ranking.py` |
| Brief story deduplication | `rapidfuzz.fuzz.token_set_ratio` within same category | `>= 75` suppresses duplicate bullet | `core/brief.py` |
| Duplicate source detection | `fuzz.ratio` on source URLs OR duplicate-item yield ratio (60d) | URL `>= 92` OR `dup/total >= 0.60` (min 5 items) | `core/audit.py` |
| Declining relevance audit | 30-day rolling material yield & relevance delta | `(n >= 5 and material == 0)` OR `avg_recent < avg_prev - 0.75` | `core/audit.py` |

---

### 6.4 Throttling & Rate-Limit Equations

- **LLM Client Throttling (`core/llm.py`):** Thread-safe lock enforces $\Delta t \ge \Delta_{\min}$ where $\Delta_{\min}(\text{gemini}) = 4.2\text{ s}$ (~14 RPM, safely inside 15 RPM free tier) and $\Delta_{\min}(\text{groq}) = 2.5\text{ s}$ (~24 RPM, inside 30 RPM free tier). On HTTP `429`/`503`/quota errors, provider enters a $60\text{ s}$ cooldown and calls automatically route to the healthy provider. Retry backoff between full cycles is $3 \times (\text{attempt} + 1)$ seconds.
- **Polite Crawler Delay (`core/web.py`):** Per-domain lock enforces $\Delta t_{\text{domain}} \ge 1.5\text{ s}$ (`CRAWL_DELAY_SECONDS`). Full article fetching is capped at `ARTICLE_FETCH_LIMIT = 3` per source per run.

---

## 7. Anti-Fabrication & Grounding Architecture

To **reduce fabrication risk**, **6 deterministic Python guardrails** wrap LLM outputs *(note: these verify provenance, IDs, URLs, and verbatim quotes, while strategic interpretations and recommendations remain AI analysis explicitly separated from factual evidence)*:

1. **Verified-Fact URL Guard (`core/research.py`):** Every fact marked `"verified"` must cite a normalized URL present in `allowed_norm` (the exact set of pages and search results actually fetched). Otherwise Python silently downgrades it to `"assumption"`.
2. **Live Competitor Verification (`core/discovery.py`):** LLM-proposed competitors are never stored on faith — each must pass live HTTP fetch or official-site search verification (`verified = True`).
3. **Strict `item_id` Binding (`core/analysis.py`):** Any signal returned by the LLM whose `item_id` is not in the current 8-item batch dictionary `by_id` is immediately discarded.
4. **Exact Verbatim Evidence-Quote Guard (`core/analysis.py`):** `quote_in_text(quote, it.text)` normalizes case/punctuation/whitespace and requires exact substring containment (`q in t`, min 15 chars) — rejecting altered numbers (e.g., `29%` vs `92%`) or inserted negations. If the quote does not match verbatim, `evidence_verified` is set to `False`, evidence strength receives a $0.8\times$ penalty, and `evidence_quote` is overwritten with `it.snippet[:300]` explicitly labelled as a raw source snippet. The same exact rule guards `customer_language`.
5. **Source-Grounded Dates & Undated Guard (`core/analysis.py`, `core/ranking.py`):** Source metadata timestamps always take precedence over model-extracted dates, and undated items receive capped recency (`0.25`) and explicit *"date unknown"* labels.
6. **Brief Citation & Appendix Grounding (`core/brief.py`):** The LLM returns structured synthesis referencing integer `signal_ids`. `valid_ids()` drops any hallucinated ID not in `sig_map`, and **every quote, URL, publication date, discovery date, verification badge, and score in Sections 2–5 and Section 10 (Source Appendix) is rendered deterministically from SQLAlchemy**, never copied from LLM output. Empty categories explicitly report *"No material developments detected this period."*

---

## 8. File-by-File & Function-by-Function Code Walkthrough

### Core Configuration, LLM & Networking

#### 1. [core/config.py](../core/config.py)
- Suppresses harmless `urllib3` SOCKS dependency warnings.
- Loads `.env` from repo root via `python-dotenv`.
- `_secret(name, default)`: reads `os.getenv` first, falling back to `st.secrets` for Streamlit Cloud deployment.
- Exports `GEMINI_API_KEY`, `GEMINI_MODEL` (`gemini-3.5-flash-lite`), `GROQ_API_KEY`, `GROQ_MODEL` (`openai/gpt-oss-120b`), `DATABASE_URL` (auto-resolving relative `sqlite:///data/...` paths to absolute POSIX paths), `USER_AGENT`, `CRAWL_DELAY`, and `MAX_ITEMS_PER_SOURCE`.

#### 2. [core/llm.py](../core/llm.py)
- `_throttle(provider)`: thread-safe minimum spacing between requests per provider.
- `_gemini(...)`: calls `google.genai.Client().models.generate_content()` with `response_mime_type="application/json"`.
- `_groq(...)`: calls `groq.Groq().chat.completions.create()` with `response_format={"type": "json_object"}`.
- `_parse_json(text)`: strips accidental markdown code fences and extracts the outermost JSON `{...}` or `[...]` block if wrapped in prose.
- `complete(prompt, system, temperature, json_mode, schema, retries)`: cycles across configured providers (`providers()`), skips cooled-down providers when a fallback exists, tracks live `USAGE = {"gemini", "groq", "errors"}`, optionally validates via Pydantic `schema.model_validate()`, and triggers 60s failover on `429`/`503`/quota/rate errors.

#### 3. [core/web.py](../core/web.py)
- `normalize_url(url)`: lowercases scheme/host, removes `www.`, strips trailing `/` and 10 tracking parameters (`utm_*`, `fbclid`, `gclid`, `ref`, `ocid`, `cvid`).
- `robots_allowed(url)` / `_get_robots(url)`: fetches and caches `/robots.txt` per origin using stdlib `urllib.robotparser.RobotFileParser`.
- `fetch(url, timeout, check_robots, extra_headers)`: enforces `robots_allowed` (raising `RobotsDisallowed` if blocked), waits per-domain via `_polite_wait()`, sends explicit `SignalStackBot/1.0` headers via `httpx.get`.
- `extract(html, url)`: uses `trafilatura.extract` + `extract_metadata` for clean main-body text, title, and publication date, unescaping HTML entities (`html.unescape`).
- `parse_date(s)`: parses RFC 2822, ISO-8601, `YYYY-MM-DD`, and `YYYYMMDDHHMMSS` timestamps into naive UTC `datetime`.
- `page_links(html, base_url)` & `find_feeds(html, base_url)`: extracts deduplicated internal links and `<link type="application/rss+xml|atom+xml">` feed URLs.
- `web_search(query, max_results)`: queries `ddgs.DDGS().text()`, strips sponsored/ad URLs (`AD_DOMAINS`, `aclick`, `/y.js`), and unescapes HTML entities.
- `news_search(query, max_results)`: queries Bing News RSS (`allowed` by `bing.com/robots.txt`), unpacks redirect `url=` query parameters to get direct publisher URLs, extracts dates & publisher names.

---

### Stage 1: Company Understanding & Adaptive Interview

#### 4. [core/research.py](../core/research.py)
- `crawl_company_site(url, max_pages=8)`: fetches homepage, scores internal links against 21 `KEY_PAGE_HINTS` (`about`, `service`, `product`, `pricing`, `blog`, `news`, etc.), skips binary/auth URLs, and extracts up to 8 pages.
- `public_search(name, url)`: runs 4 targeted `ddgs` queries (site/brand, reviews, funding/launch, alternatives/competitors) plus Bing News RSS.
- `run_research(company_id)`: combines site + web evidence (capped at 45,000 chars), prompts the LLM to classify facts across 13 `PROFILE_FIELDS` + `research_gaps`, runs the verified-URL guard, persists `ProfileFact` rows, stores research metadata in `Company.research`, advances `Company.stage` to `"researched"`, and logs a `JobRun`.
- `profile_text(company_id)`: renders a compact, tag-annotated (`[V]`, `[A]`, `[F]`) company profile + interview transcript consumed by all downstream prompts.

#### 5. [core/interview.py](../core/interview.py)
- `MAIN_QUESTIONS = 10`, `MAX_FOLLOWUPS = 3`, `THEMES = [10 strategic founder themes]`.
- `status(company_id)`: tracks completed main questions, pending unanswered question, and completion flag.
- `next_question(company_id)`: prompts the LLM with the profile, research gaps, covered/uncovered themes, all asked questions, and the last Q&A. Allows an adaptive follow-up (`is_followup=True`) when the previous answer opened a valuable thread and budget remains. Rejects any generated question with `fuzz.token_set_ratio > 85` against prior questions.
- `answer(qa_id, text)`, `skip(qa_id)`, `edit_answer(qa_id, text)`: records answers, marks confidential skips, and bumps `Company.context_version` on edits.
- `build_structured_profile(company_id)`: extracts structured `status="founder"` facts from all answered questions (ignoring skipped ones) and advances `Company.stage` to `"interviewed"`.

---

### Stage 2: Source Discovery, Validation & Context Reassessment

#### 6. [core/validator.py](../core/validator.py)
- `resolve_site(url)`: checks `robots.txt`, fetches URL, detects XML/RSS/Atom feeds directly or via HTML `<link>` autodiscovery, or falls back to HTML page monitoring.
- `validate(candidate)`: validates all 4 source mechanisms (`news_query`, `hn_query`, `web_search`, `site`/`rss`/`html`), computes `recency`, blended `credibility`, `specificity`, and `recommended` boolean, and records sample titles / error reasons in `validation` JSON.

#### 7. [core/discovery.py](../core/discovery.py)
- `_competitor_evidence(company)`: searches `"<name>" alternatives`, `"<name>" vs`, `top <industry> companies <geo>`, and `best <industry> <geo>` to ground competitor candidates in real search results.
- `_verify_competitor(c)`: verifies each candidate's website loads (`HTTP < 400`); falls back to official-site search excluding stopwords and non-official directories (`wikipedia.org`, `linkedin.com`, `g2.com`, etc.).
- `discover_competitors(company_id)`: runs parallel verification (`ThreadPoolExecutor(max_workers=4)`), keeps up to 10 verified competitors/substitutes (excluding self).
- `_competitor_source_candidates(comp)`: pairs every verified competitor with a disambiguated `news_query` AND its website/blog page (preferring `/blog`, `/news`, `/press`, `newsroom`).
- `propose_sources(company_id, extra)`: prompts the LLM for 6–9 problem-focused `customers` sources and 8–12 material `market` sources with concrete reasons.
- `build_signal_stack(company_id)`: orchestrates competitor discovery + source proposal + parallel validation (`ThreadPoolExecutor(max_workers=6)`) + `_ensure_internal_source()`, saving all sources and advancing stage to `"stacked"`.
- `approve_recommended(company_id)` & `add_manual_source(...)`: bulk approval of validated recommended sources + live-validated manual additions.
- `reassess_after_context_change(company_id, change_note)`: increments `context_version`, asks the LLM to decide `keep` vs. `remove` for every active source under the new strategic context, updates source statuses/specificity, discovers & validates new gap-filling sources (`discovered_by="context_update"`), and persists a Markdown diff report in `audits` (`kind="context_change"`).

---

### Stage 3: Monitoring, Crawling & Internal Uploads

#### 8. [core/crawler.py](../core/crawler.py)
- 5 specialized fetchers (`FETCHERS`):
  - `_items_rss`: uses conditional HTTP headers (`If-None-Match`, `If-Modified-Since`, handling `304 Not Modified`), parses entries via `feedparser`.
  - `_items_news`: fetches Bing News RSS entries for stored query URL.
  - `_items_hn`: fetches latest stories from Hacker News Algolia API.
  - `_items_search`: runs `web_search` and enforces `site:<domain>` constraints strictly so community sources never leak off-domain links.
  - `_items_html`: hashes extracted page text against `src.page_hash` to emit `[Page snapshot]` / `[Page changed]` versioned items, and discovers article-like links on blog/news listing pages.
- `crawl_source(s, src, run_id, recent_titles)`: normalizes URLs, skips already-seen non-snapshot URLs, fetches full article text for up to 3 items per source (`_fetch_article`), checks exact SHA-256 content duplicates and ≥92% fuzzy title duplicates (45-day window), increments `version` on changed pages, updates source health stats (`last_success`, `fail_count`, `newest_item_at`, `items_total`).
- `crawl_company(...)`: runs across approved (or selected) sources inside a `try/except/finally` block logging per-source metrics into `JobRun` and advancing stage to `"monitored"`.

#### 9. [core/internal.py](../core/internal.py)
- `parse_file(filename, data)`: parses `.csv` (`pandas.read_csv`), `.xlsx`/`.xls` (all sheets via `pandas.read_excel` + `openpyxl`), `.pdf` (`pypdf.PdfReader`), and `.txt`/`.md`.
- `_table_to_text(df, filename)`: pre-computes **exact aggregate counts** for low-cardinality columns (`1 <= unique <= 25` and `top_count > 1`) before serializing rows — so the LLM receives exact lost-deal / objection totals instead of guessing counts.
- `ingest(company_id, filename, data, label)`: stores an `InternalDoc` record (preserving disclosure labels like synthetic test notices) and splits content into ≤2,500-character `RawItem` chunks (`category="internal"`) ready for the standard analysis & ranking pipeline.

---

### Stage 4: Analysis, Ranking & Briefing

#### 10. [core/analysis.py](../core/analysis.py)
- `analyze_company(company_id, max_items=80)`: fetches un-analyzed, non-duplicate `RawItem`s ordered by recency, sends batches of 8 items + company profile + competitor list to the LLM, enforces `item_id` binding, verbatim `quote_in_text()` verification, `customer_language` verification, and date grounding, stores `Signal` rows, triggers `rank_company()`, and logs stats (`signals`, `material`, `quote_mismatch`, `batches_failed`) in `JobRun` inside `try/except/finally`.

#### 11. [core/ranking.py](../core/ranking.py)
- `rank_company(company_id, s)`: computes all 6 factors and 3 separate trust measures (`source_reliability`, `evidence_strength`, `relevance`), cross-domain corroboration, 60-day novelty, composite `score`, and generates a plain-English `why_ranked` string explaining every high-scoring factor and corroborating domain.

#### 12. [core/brief.py](../core/brief.py)
- `generate_brief(company_id, days, trigger, job_run_id)`:
  - Selects material signals within `[now - days, now]` ordered by `score DESC`.
  - Deduplicates near-identical stories (`token_set_ratio >= 75`) within each category so breaking news covered by many outlets doesn't crowd out other developments.
  - Prompts the LLM to synthesize Executive Summary (up to 5 items), category insights, ≥3 actionable Opportunities, Risks & Threats, Recommended Actions (with priority and role owner), What We Should Watch, and Limitations.
  - Renders all 10 required sections deterministically with `[[S<id>]](#s<id>)` anchor links, explicit Internal upload disclosure notices in Section 5, and the complete Section 10 Source Appendix table.
  - Persists both the `Brief` record and individual `Action` rows for interactive status tracking.
- `to_html(markdown_text, title)`: converts Markdown + tables into a clean, self-contained, email-ready HTML document.

---

### Stage 5: Audit, Automation, Dashboard & Tooling

#### 13. [core/audit.py](../core/audit.py)
- `run_audit(company_id, trigger, discover_new)`:
  - Concurrently re-validates all active/pending non-upload sources (`_check_alive`).
  - Classifies **dead** sources (HTTP 4xx / robots block / repeated failures, marking approved dead ones `status="dead"`), **inactive** sources (dated newest item >30d old OR undated with 0 items collected), **duplicate** sources (URL similarity ≥92% OR ≥60% duplicate item yield over 60d), and **declining/low-relevance** sources (≥5 analyzed items with 0 material yield OR >0.75 relevance drop vs. previous 30d).
  - Optionally proposes and validates up to 6 new high-value candidate sources (`discovered_by="audit"`).
  - Persists a Markdown Monthly Source-Health Report in `audits` (`kind="monthly"`).

#### 14. [core/jobs.py](../core/jobs.py) & [jobs/__main__.py](../jobs/__main__.py)
- `run_weekly(company_id, trigger, days)`: orchestrates `crawl_company -> analyze_company -> generate_brief` inside one parent `JobRun` (using a 30-day window for a company's first brief and 7 days thereafter).
- `run_monthly(company_id, trigger)`: runs `run_audit`.
- `build_scheduler()` / `refresh_jobs(sched)`: configures an `APScheduler` `BackgroundScheduler` with one weekly (or daily) brief `CronTrigger` and one monthly audit `CronTrigger` per company using each company's timezone & time settings.
- `jobs/__main__.py`: exposes `python -m jobs weekly|monthly|daemon [--company ID]`, returning exit code `1` on failures so GitHub Actions surfaces alerts automatically.

#### 15. [server.py](../server.py) & [frontend/](../frontend/) (`index.html`, `styles.css`, `app.js`)
- `server.py`: FastAPI application managing DB initialization & `APScheduler` lifespan, password/read-only header guard (`X-App-Password`), JSON endpoints for all 8 dashboard views, multipart internal file upload, Markdown/HTML brief downloads, and static hosting of `frontend/`.
- `frontend/`: Pure Brutalist HTML/CSS/JS SPA using `--pure-black-brutal: #000000`, `--pure-white-brutal: #FFFFFF`, `--warning-red-brutal: #FF0000`, `--system-blue-brutal: #0000FF`, `--brutal-border-width: 4px`, `--font-brutal: 'Courier New', monospace`, native `[+]`/`[-]` `<details>` accordions (zero broken icon fonts), instantaneous client-side feed filtering, and responsive mobile collapse below 900px.

#### 16. Tests & Utility Scripts
- [tests/test_core.py](../tests/test_core.py): offline unit & integration test suite using an isolated temporary SQLite DB verifying URL normalization, quote guard, CSV/Excel/TXT ingestion, ranking math, corroboration, novelty, HTML export, APScheduler registration, failed-run logging, and validator resilience.
- [scripts/run_live_demos.py](../scripts/run_live_demos.py): automated live demo runner executing the complete pipeline for MeetUniversity, Zerodha, and Freshworks.
- [scripts/export_evidence.py](../scripts/export_evidence.py): exports the latest brief **for each** configured company (`samples/*.md` & `.html`) and generates [TEST_EVIDENCE.md](TEST_EVIDENCE.md) directly from the SQLite/Postgres database.

---

## 9. Automation, Scheduling & Reliability

Free web hosts (like Streamlit Community Cloud) sleep after inactivity, which would pause an in-process scheduler. Signal Stack solves this with a **dual-scheduler architecture**:

1. **In-Process `APScheduler` (`ui/pages.py` + `core/jobs.py`):** Starts once via `@st.cache_resource`, schedules per-company weekly/daily and monthly jobs in each company's chosen timezone, and refreshes immediately whenever Settings or companies change.
2. **Cloud `GitHub Actions` Cron:**
   - [.github/workflows/weekly.yml](../.github/workflows/weekly.yml): runs every Monday at `01:30 UTC` (`07:00 IST`) plus manual `workflow_dispatch`, executing `python -m jobs weekly`.
   - [.github/workflows/monthly.yml](../.github/workflows/monthly.yml): runs on the 1st of every month at `01:30 UTC` (`07:00 IST`), executing `python -m jobs monthly`.
   - Both connect to the same cloud `DATABASE_URL` (Neon/Supabase PostgreSQL), so reports and audits appear in the dashboard even while the web container is asleep.
3. **Observability & Failure Recovery:** Every operation writes start/finish timestamps, per-source stats, and stack traces into `job_runs`. Any failed run within 7 days renders a top-of-page `st.error` banner via `failure_banner()`.

---

## 10. Live Demonstration Results & Verification Summary

> **Demo Disclosure:** All external web/news/regulatory records, competitor websites, and crawled developments below are live real-world data. Founder interview answers and the MeetUniversity context-change prompt were simulated for demonstration purposes; MeetUniversity's internal CSV (`sample_internal_crm_demo.csv`) is synthetic test data uploaded solely to demonstrate internal ingestion.

### 10.1 Verified Live Metrics (Stored in `data/signal_stack.db`)

| Company | Industry | Stage | Context v | Interview Qs | Competitors | Approved Sources | Unique External | Snapshots | Duplicates | Synthetic Internal | Unanalysed Backlog | Material Signals | Briefs |
|---|---|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| **MeetUniversity** | EdTech / Study Abroad | `monitored` | 2 | 11 (1 follow-up, 1 skipped) | 6 | **22** | **114** | 7 | 9 | 2 | 0 | 67 | 4 |
| **Zerodha** | Fintech / Stockbroking | `monitored` | 1 | 11 (1 follow-up, 1 skipped) | 10 | 16 | **107** | 6 | 4 | 0 | 33 | 42 | 3 |
| **Freshworks** | B2B SaaS (CX / ITSM) | `monitored` | 1 | 10 (1 skipped) | 10 | 20 | **163** | 1 | 1 | 0 | 84 | 46 | 3 |
| **Total** | **3 distinct industries** | | | **32 unique Qs** | **26 verified** | **58** | **384** | **14** | **14** | **2** | **117** | **155** | **10** |

### 10.2 Real External Intelligence Highlights Captured Live
- **MeetUniversity:** Captured UK study visa refusals hitting an 11-year high with Indian student grants down 29% YoY (`Business Standard`), Reform UK's pledge to cut the Graduate Route to 30 days (`The PIE News`), primary `gov.uk` UK Home Office SELT & UKRI updates (`evidence_strength = 1.00`), recurring student Reddit discussions on tuition-free German medical PG (2 linked reports) and computing in Ireland (with extracted sentiment & alternatives considered), and IDP Education's destination blog updates. Context-change reassessment to Germany/Ireland PG + loans removed 11 obsolete sources and added 11 targeted European/loan sources.
- **Zerodha:** Captured breaking news of Groww overtaking Zerodha in NSE active F&O traders (27.8% share, corroborated across 4 independent domains), Angel One overtaking Zerodha to become #2 in active NSE clients, Dhan's commodity derivatives & TradingView positioning, and AMFI SIP inflows crossing ₹32,000 crore for 3 straight months.
- **Freshworks:** Captured Intercom's Workforce Management launch, Zendesk CEO's 90% AI-handled support claim (corroborated), Salesforce + AWS Quick AI plugin beta, Microsoft Dynamics 365 Work IQ GA, and Workday EU Sovereign Cloud enhancements.

### 10.3 Synthetic Data Ingestion Test (Internal Intelligence)
- **MeetUniversity (`sample_internal_crm_demo.csv`):** A clearly labelled synthetic 8-row CRM export (`SYNTHETIC SAMPLE TEST DATA`) was ingested to verify `core/internal.py`'s exact aggregate frequency computation, chunking, sentiment extraction, and Section 5 rendering with an explicit synthetic-data disclosure banner.

### 10.4 Key Edge Cases Resolved During Testing
1. **Free-Tier Model Lifecycle Adaptation:** Switched to active free-tier models (`gemini-3.5-flash-lite` primary + `openai/gpt-oss-120b` Groq fallback) with 429 and 503 cooldown failover.
2. **LLM JSON Shape Normalization:** Handled bare JSON arrays returned by LLMs across all callers (`research.py`, `interview.py`, `discovery.py`, `analysis.py`, `brief.py`).
3. **Strict Verbatim Quote Matching:** Replaced fuzzy `partial_ratio >= 90` with exact normalized substring matching so altered numbers (`29%` → `92%`) or negations cannot pass as verified quotes.
4. **Undated Item Recency Cap:** Capped recency at `0.25` and added explicit *"date unknown"* labels for undated search/community items so historical Reddit posts are never treated as "0 days old".
5. **Apex `gov.uk` Domain Recognition & Regulator Audit Logic:** Fixed `gov.uk` matching to `primary_official` and refined monthly audit declining-relevance rules so high-volume regulator feeds yielding material signals aren't falsely flagged.
6. **Strict `site:<domain>` Enforcement & Period-Key Scheduler Lock:** Enforced `site:` domain filters in web-search crawling and added `(company_id, job_type, period_key)` locking plus `ENABLE_IN_PROCESS_SCHEDULER` and `REQUIRE_CLOUD_DB` guards.

---

## 11. Deployment & Testing Reference

### 11.1 Local Run & Tests
```powershell
# 1. Activate environment
.\.venv\Scripts\Activate.ps1

# 2. Run unit & integration tests (isolated temp DB, no API calls needed)
python tests/test_core.py

# 3. Launch dashboard (pre-loaded with MeetUniversity, Zerodha, Freshworks)
streamlit run app.py

# 4. Run scheduled jobs manually
python -m jobs weekly --company 1
python -m jobs monthly --company 1
```

### 11.2 Free Cloud Deployment
1. Push repository to GitHub (`.env` stays ignored; `data/signal_stack.db` is included so local clones match the demonstrated state immediately).
2. Create a free PostgreSQL database on **Neon** (`neon.tech`) and copy `DATABASE_URL` (`postgresql+psycopg2://...`).
3. Deploy `app.py` on **Streamlit Community Cloud** (`share.streamlit.io`) and set `GEMINI_API_KEY`, `GROQ_API_KEY`, `DATABASE_URL`, `ENABLE_IN_PROCESS_SCHEDULER=false`, and optional `APP_PASSWORD` in **Settings → Secrets**.
4. Add `DATABASE_URL`, `GEMINI_API_KEY`, and `GROQ_API_KEY` in **GitHub → Settings → Secrets and variables → Actions** to activate `.github/workflows/weekly.yml` and `monthly.yml` (both enforce `REQUIRE_CLOUD_DB=true`).
