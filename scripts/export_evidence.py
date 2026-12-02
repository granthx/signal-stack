"""Export sample briefs and a structured docs/TEST_EVIDENCE.md report from the database.

Run after completing the MeetUniversity + 2 stress-test company runs:
    python scripts/export_evidence.py
"""
from __future__ import annotations

import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from core.brief import to_html  # noqa: E402
from db.models import Audit, Brief, Company, Competitor, InterviewQA, JobRun, RawItem, Signal, Source, get_session  # noqa: E402


def slug(name: str) -> str:
    return re.sub(r"[^a-z0-9]+", "_", name.lower()).strip("_")


def main():
    s = get_session()
    comps = s.query(Company).order_by(Company.id).all()
    if not comps:
        print("No companies in database yet.")
        return
    samples_dir = ROOT / "samples"
    samples_dir.mkdir(exist_ok=True)
    docs_dir = ROOT / "docs"
    docs_dir.mkdir(exist_ok=True)

    md = ["# Signal Stack — Test Evidence & Minimum Target Verification", "",
          "> **Disclosure:** All external web/news/regulatory records, competitors, and crawled sources below are 100% live real-world data. "
          "Founder interview responses and the MeetUniversity context-change scenario were simulated for demonstration purposes; "
          "MeetUniversity's internal CSV (`sample_internal_crm_demo.csv`) is synthetic test data uploaded solely to demonstrate internal file ingestion.", "",
          "## 1. Company Summary Metrics (Real External vs. Snapshots / Duplicates / Synthetic)", "",
          "| Company | Website | Stage | Context v | Interview Qs | Competitors | Approved Sources | Unique External | Snapshots | Duplicates | Synthetic Internal | Unanalysed Backlog | Material Signals | Briefs |",
          "|---|---|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|"]
    tot_records = tot_unique_ext = 0
    for c in comps:
        n_qa = s.query(InterviewQA).filter(InterviewQA.company_id == c.id).count()
        n_comp = s.query(Competitor).filter(Competitor.company_id == c.id, Competitor.status == "active").count()
        n_src = s.query(Source).filter(Source.company_id == c.id, Source.status == "approved").count()
        all_items = s.query(RawItem).filter(RawItem.company_id == c.id).all()
        n_rec = len(all_items)
        n_dups = sum(1 for x in all_items if x.duplicate_of is not None)
        n_int = sum(1 for x in all_items if x.category == "internal")
        n_snap = sum(1 for x in all_items if x.duplicate_of is None and x.category != "internal" and (x.title or "").startswith("[Page "))
        n_ext = n_rec - n_dups - n_int - n_snap
        n_un = sum(1 for x in all_items if not x.analyzed and x.duplicate_of is None)
        n_sig = s.query(Signal).filter(Signal.company_id == c.id, Signal.material == True).count()  # noqa
        briefs = s.query(Brief).filter(Brief.company_id == c.id).order_by(Brief.id.desc()).all()
        tot_records += n_rec
        tot_unique_ext += n_ext
        md.append(f"| {c.name} | {c.url} | {c.stage} | {c.context_version} | {n_qa} | {n_comp} | {n_src} | {n_ext} | {n_snap} | {n_dups} | {n_int} | {n_un} | {n_sig} | {len(briefs)} |")
        if briefs:
            latest = briefs[0]
            base = samples_dir / f"brief_{slug(c.name)}"
            base.with_suffix(".md").write_text(latest.markdown, encoding="utf-8")
            base.with_suffix(".html").write_text(to_html(latest.markdown, f"Monday Brief — {c.name}"), encoding="utf-8")
            print(f"Exported {base.with_suffix('.md')} and .html")

    md += ["", f"**Total unique external records (excluding duplicates, snapshots & synthetic chunks):** {tot_unique_ext} *(total stored rows: {tot_records})*", "",
           "### Approved Sources by Category", ""]
    for c in comps:
        cats = {}
        for src in s.query(Source).filter(Source.company_id == c.id, Source.status == "approved").all():
            cats[src.category] = cats.get(src.category, 0) + 1
        md.append(f"- **{c.name}:** " + ", ".join(f"{k}: {v}" for k, v in sorted(cats.items())))
    md += ["", "## 2. Adaptive Interview Comparison (Proving Non-Identical Questions)", ""]
    for c in comps:
        qas = s.query(InterviewQA).filter(InterviewQA.company_id == c.id).order_by(InterviewQA.q_no).all()
        md.append(f"### {c.name}")
        for q in qas:
            md.append(f"{q.q_no}. `[{q.theme}]` {q.question}")
        md.append("")

    md += ["## 3. Discovered Competitors Comparison", ""]
    for c in comps:
        cp = s.query(Competitor).filter(Competitor.company_id == c.id).all()
        md.append(f"- **{c.name} ({len(cp)}):** " + ", ".join(f"{x.name} ({x.kind})" for x in cp))

    md += ["", "## 4. Context-Change Reassessment & Monthly Audits", ""]
    audits = s.query(Audit).order_by(Audit.id.desc()).all()
    for a in audits:
        cname = next((c.name for c in comps if c.id == a.company_id), str(a.company_id))
        md.append(f"### {cname} — `{a.kind}` ({a.created_at:%Y-%m-%d %H:%M} UTC)")
        md.append(a.report_md)
        md.append("")

    md += ["## 5. Job Run History (Including Scheduled & Failed Runs)", "",
           "| Run ID | Company | Job | Trigger | Status | Started (UTC) | Stats | Error |",
           "|---:|---|---|---|---|---|---|---|"]
    runs = s.query(JobRun).order_by(JobRun.id.desc()).limit(30).all()
    for r in runs:
        cname = next((c.name for c in comps if c.id == r.company_id), "all")
        st_str = str({k: v for k, v in (r.stats or {}).items() if k != "per_source"}).replace("|", "/")[:120]
        err = (r.error or "").replace("\n", " ").replace("|", "/")[:120]
        md.append(f"| {r.id} | {cname} | {r.job_type} | {r.trigger} | {r.status} | {r.started_at:%Y-%m-%d %H:%M} | {st_str} | {err} |")

    out = docs_dir / "TEST_EVIDENCE.md"
    out.write_text("\n".join(md) + "\n", encoding="utf-8")
    print(f"Wrote {out}")
    s.close()


if __name__ == "__main__":
    main()
