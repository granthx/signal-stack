"""Adaptive founder interview: one question at a time, generated from research + prior answers."""
from __future__ import annotations

from rapidfuzz import fuzz

from core import llm
from core.research import profile_text
from db.models import Company, InterviewQA, ProfileFact, get_session, utcnow

MAIN_QUESTIONS = 10
MAX_FOLLOWUPS = 3

THEMES = [
    "business_lines_revenue", "highest_value_segments", "customer_problems_unmet_needs", "why_customers_choose_us",
    "competitors_substitutes", "industry_market_changes", "material_risks_developments", "growth_priorities_6_12m",
    "internal_data_signals", "decisions_to_support",
]

Q_PROMPT = """You are interviewing the founder of this company to configure a business intelligence system.

COMPANY PROFILE (from initial research; V=verified, A=assumption):
{profile}

RESEARCH GAPS (things we could not verify):
{gaps}

THEMES ALREADY COVERED: {covered}
THEMES NOT YET COVERED: {uncovered}

QUESTIONS ALREADY ASKED (never repeat or paraphrase these):
{asked}

LAST ANSWER: {last}

Main questions asked so far: {n_main}/{max_main}. Follow-ups used: {n_follow}/{max_follow}.
{followup_rule}

Write the next single question. Requirements:
- Specific to THIS company's business, industry and research findings (mention concrete products, segments, markets or assumptions from the profile). Generic questions are not acceptable.
- Where research made an assumption, ask the founder to confirm/correct it.
- One question only, concise (max 2 sentences), answerable in a few lines.

Return JSON: {{"question": "...", "theme": "<one theme id from the theme list or 'followup'>", "is_followup": true|false,
"rationale": "why this question matters for configuring the intelligence system (1 sentence)"}}
Theme list: {themes}
"""


def _qas(s, company_id):
    return s.query(InterviewQA).filter(InterviewQA.company_id == company_id).order_by(InterviewQA.q_no).all()


def status(company_id: int) -> dict:
    s = get_session()
    qas = _qas(s, company_id)
    s.close()
    n_main = sum(1 for q in qas if not q.is_followup and (q.answered or q.skipped))
    pending = next((q for q in qas if not q.answered and not q.skipped), None)
    return {"qas": qas, "n_main_done": n_main, "pending": pending, "complete": n_main >= MAIN_QUESTIONS and pending is None}


def next_question(company_id: int) -> InterviewQA | None:
    st = status(company_id)
    if st["pending"]:
        return st["pending"]
    if st["complete"]:
        return None
    s = get_session()
    company = s.get(Company, company_id)
    qas = _qas(s, company_id)
    n_main = sum(1 for q in qas if not q.is_followup)
    n_follow = sum(1 for q in qas if q.is_followup)
    covered = sorted({q.theme for q in qas if q.theme and q.theme != "followup"})
    uncovered = [t for t in THEMES if t not in covered]
    last = qas[-1] if qas else None
    last_txt = "(none yet)"
    if last:
        last_txt = f"Q: {last.question}\nA: {'[founder skipped - confidential]' if last.skipped else last.answer}"
    can_follow = last is not None and not last.skipped and not last.is_followup and n_follow < MAX_FOLLOWUPS
    followup_rule = (
        "If the LAST ANSWER is vague, surprising, or opens an important thread that affects which sources/competitors to monitor, "
        "you MAY ask ONE follow-up on it (is_followup=true). Otherwise ask a new main question on an uncovered theme."
        if can_follow
        else "Do NOT ask a follow-up now; ask a new main question on an uncovered theme (is_followup=false)."
    )
    prompt = Q_PROMPT.format(
        profile=profile_text(company_id)[:9000],
        gaps="\n".join(f"- {g}" for g in company.research.get("research_gaps", [])) or "(none)",
        covered=", ".join(covered) or "(none)",
        uncovered=", ".join(uncovered) or "(all covered - go deeper on the most decision-relevant area)",
        asked="\n".join(f"- {q.question}" for q in qas) or "(none)",
        last=last_txt,
        n_main=n_main, max_main=MAIN_QUESTIONS, n_follow=n_follow, max_follow=MAX_FOLLOWUPS,
        followup_rule=followup_rule, themes=", ".join(THEMES),
    )
    data = {}
    for _ in range(2):
        raw = llm.complete(prompt, temperature=0.5)
        if isinstance(raw, list) and raw and isinstance(raw[0], dict):
            raw = raw[0]
        data = raw if isinstance(raw, dict) else {}
        if not data.get("question"):
            continue
        dup = any(fuzz.token_set_ratio(data.get("question", ""), q.question) > 85 for q in qas)
        if not dup:
            break
        prompt += "\nYour previous attempt repeated an earlier question. Ask something different."
    is_follow = bool(data.get("is_followup")) and can_follow
    qa = InterviewQA(
        company_id=company_id,
        q_no=len(qas) + 1,
        theme="followup" if is_follow else (data.get("theme") or (uncovered[0] if uncovered else "general")),
        question=data.get("question", "").strip(),
        rationale=data.get("rationale", ""),
        is_followup=is_follow,
    )
    s.add(qa)
    s.commit()
    s.close()
    return qa


def answer(qa_id: int, text: str):
    s = get_session()
    qa = s.get(InterviewQA, qa_id)
    qa.answer, qa.answered, qa.skipped = text.strip(), True, False
    s.commit()
    cid = qa.company_id
    s.close()
    return cid


def skip(qa_id: int):
    s = get_session()
    qa = s.get(InterviewQA, qa_id)
    qa.skipped, qa.answered, qa.answer = True, False, ""
    s.commit()
    s.close()


def edit_answer(qa_id: int, text: str):
    """Founder updates an answer later -> bump context version so the Signal Stack can be reassessed."""
    s = get_session()
    qa = s.get(InterviewQA, qa_id)
    qa.answer, qa.answered, qa.skipped = text.strip(), bool(text.strip()), not bool(text.strip())
    c = s.get(Company, qa.company_id)
    c.context_version += 1
    s.commit()
    s.close()


STRUCT_PROMPT = """Convert this founder interview into structured profile facts.

{qa}

Return JSON: {{"facts": [{{"field": "<one of: offerings, revenue_streams, customer_segments, geography, positioning, differentiators,
customer_problems, competitors_named_by_founder, market_changes, risks, growth_priorities, internal_data, decisions_to_support>",
"value": "concise fact as stated by the founder"}}]}}
Only include what the founder actually said. Skipped questions produce no facts."""


def build_structured_profile(company_id: int) -> int:
    s = get_session()
    qas = [q for q in _qas(s, company_id) if q.answered]
    if not qas:
        s.close()
        return 0
    qa_txt = "\n".join(f"Q: {q.question}\nA: {q.answer}" for q in qas)
    data = llm.complete(STRUCT_PROMPT.format(qa=qa_txt), temperature=0.1)
    facts_list = data if isinstance(data, list) else (data.get("facts", []) if isinstance(data, dict) else [])
    s.query(ProfileFact).filter(ProfileFact.company_id == company_id, ProfileFact.status == "founder").delete()
    n = 0
    for f in facts_list:
        if isinstance(f, dict) and f.get("value"):
            s.add(ProfileFact(company_id=company_id, field=f.get("field", "other")[:80], value=f["value"], status="founder", source_url="founder interview"))
            n += 1
    c = s.get(Company, company_id)
    if c.stage in ("created", "researched"):
        c.stage = "interviewed"
    c.research = {**c.research, "interview_completed_at": utcnow().isoformat()}
    s.commit()
    s.close()
    return n
