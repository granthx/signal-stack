# Signal Stack — Company Intelligence & Executive Briefing Engine

An AI-powered business intelligence engine that turns any company into a continuously monitored business: initial website & public research (facts vs. assumptions), an adaptive 10-question founder interview, automated competitor & source discovery with validation, polite crawling & change tracking, evidence-backed signal analysis & ranking, executive Monday Morning Briefs, and automated weekly/monthly jobs.

Built **100% on free/open-source tools and genuinely free tiers** with a deliberately framework-free Python + FastAPI + SQLAlchemy + Brutalist HTML/CSS/JS stack.

---

## Quick Start (Local)

### 1. Prerequisites
- Python 3.11+
- At least one **free-tier** LLM API key (recommended: both for automatic failover):
  - **Google Gemini API** (free tier): https://aistudio.google.com/apikey
  - **Groq API** (free tier): https://console.groq.com/keys

### 2. Install & Configure
```bash
git clone <your-repo-url>
cd signal-stack

python -m venv .venv
# Windows (PowerShell):
.\.venv\Scripts\Activate.ps1
# macOS / Linux:
# source .venv/bin/activate

pip install -r requirements.txt
cp .env.example .env
```
Edit `.env` and add your `GEMINI_API_KEY` and/or `GROQ_API_KEY`.

### 3. Run the Application
```bash
python server.py
# or: uvicorn server:app --host 0.0.0.0 --port 8000
```
Open `http://localhost:8000`.

### 4. Run Automated Jobs Manually or as a Daemon
```bash
# Weekly intelligence pipeline (crawl -> analyse -> rank -> generate brief)
python -m jobs weekly
python -m jobs weekly --company 1

# Monthly Signal Stack source-health audit
python -m jobs monthly
python -m jobs monthly --company 1

# Long-running local APScheduler daemon
python -m jobs daemon
```

### 5. Run Core Tests (No API Key Required)
```bash
python tests/test_core.py
```

---

## Reproducing the Full Demonstration

1. **Company Setup:** Enter `MeetUniversity` and `https://www.meetuniversity.com`, then click **Create & research company**.
2. **Intelligence Profile:** Inspect the two separated tables — **Verified facts** (each with a fetched source URL) vs. **Assumptions** (inferred, unverified).
3. **AI Interview:** Complete the adaptive 10-question interview (supports follow-ups, skipping confidential questions, and later editing on the Profile page). Click **Build structured profile from interview**.
4. **Signal Stack:** Click **Build / rebuild Signal Stack**. The system discovers and verifies 5–10 competitors/substitutes plus customer & market sources, validates each (robots.txt, liveness, recency, credibility), and records a reason for inclusion. Click **Approve all recommended** (and review in **Source Manager**).
5. **Internal Intelligence (Optional Demo):** In **Source Manager → Internal uploads**, upload `samples/sample_internal_crm_demo.csv` (clearly labeled as synthetic test data) or any CSV/Excel/PDF/TXT file.
6. **Monitoring, Analysis & Brief:** Go to **Monday Brief** and click **Run full weekly pipeline now**. Inspect ranked signals and verbatim evidence quotes in **Intelligence Feed**, and download the 10-section report (Markdown or email-ready HTML) in **Monday Brief**.
7. **Reusability / Stress Test:** Repeat steps 1–6 for two companies in different industries (e.g., **Zerodha** and **Freshworks** / **Lenskart**). Observe completely different interviews, competitors, sources, and briefs.
8. **Business Context Change:** On **Intelligence Profile → Business context change**, enter a strategic shift (e.g., shifting focus to Germany & Ireland postgraduate admissions + education loans) and click **Reassess Signal Stack** to see sources removed, added, kept, and explained.
9. **Automation & Source Health:** In **Settings & Automation**, configure briefing schedule/timezone, run **Monthly source audit**, and inspect **Run history** (failed runs surface in a dashboard banner).
10. **Export Evidence & Sample Briefs:**
    ```bash
    python scripts/export_evidence.py
    ```

---

## Cloud Deployment (Free Tier)

1. Create a free PostgreSQL database on [Neon](https://neon.tech) or [Supabase](https://supabase.com) and copy its `DATABASE_URL` (`postgresql+psycopg2://...`).
2. Push this repository to GitHub.
3. Deploy `server.py` on [Render](https://render.com) (free Web Service: `pip install -r requirements.txt`, start command `uvicorn server:app --host 0.0.0.0 --port $PORT`) and set `GEMINI_API_KEY`, `GROQ_API_KEY`, `DATABASE_URL`, `ENABLE_IN_PROCESS_SCHEDULER=false`, and optional `APP_PASSWORD`.
4. Add `DATABASE_URL`, `GEMINI_API_KEY`, and `GROQ_API_KEY` in **GitHub Repository → Settings → Secrets and variables → Actions** so `.github/workflows/weekly.yml` and `.github/workflows/monthly.yml` run on schedule even when the free web host sleeps.

---

## Repository Structure

```text
server.py                   # FastAPI REST API + APScheduler lifespan + static frontend host
frontend/
  index.html                # Brutalist Web Design SPA shell (zero emojis, 0px geometry)
  styles.css                # Pure #FFFFFF/#000000/#FF0000/#0000FF/#FFFF00 Courier New brutalist CSS
  app.js                    # Interactive client for all 8 dashboard views
core/
  config.py                 # Environment & .env configuration
  llm.py                    # Framework-free Gemini + Groq JSON wrapper with failover & throttling
  web.py                    # Polite HTTP client (robots.txt, rate limit, trafilatura, ddgs, Bing News RSS)
  research.py               # Initial site crawl + public search -> verified vs. assumed profile
  interview.py              # Adaptive 10-question interview + follow-ups + editable answers
  discovery.py              # Grounded competitor verification, source discovery, context-change reassessment
  validator.py              # Source validation (robots.txt, liveness, RSS detection, recency, credibility)
  crawler.py                # Monitoring engine (RSS, HTML, News RSS, HN, search), hashing, dedupe, history
  internal.py               # Internal file ingestion (CSV, Excel, PDF, TXT) with aggregate pattern extraction
  analysis.py               # Batched signal analysis + verbatim evidence-quote anti-fabrication guard
  ranking.py                # 6-factor ranking with separate reliability, evidence strength & relevance
  brief.py                  # 10-section Monday Morning Brief + Source Appendix + Markdown/HTML export
  audit.py                  # Monthly Signal Stack health audit
  jobs.py                   # Weekly & monthly pipelines + APScheduler configuration
db/
  models.py                 # SQLAlchemy 2.0 ORM (12 tables, SQLite & PostgreSQL compatible)
  schema.sql                # Exported DDL schema
jobs/__main__.py            # CLI entry point for GitHub Actions / OS cron / daemon
.github/workflows/          # Scheduled GitHub Actions (weekly.yml, monthly.yml)
tests/test_core.py          # Core unit & integration tests
scripts/
  run_live_demos.py         # Reproduces the 3-company live demonstration
  export_evidence.py        # Exports sample briefs & docs/TEST_EVIDENCE.md from DB
docs/
  TECHNICAL.md              # Technical documentation (<=5 pages)
  COST.md                   # Free-tier cost statement & documented limitations
  TEST_EVIDENCE.md          # Live metrics, interviews, audits & run logs
samples/                    # 3 sample briefs (.md + .html) & labeled synthetic CRM CSV
```
