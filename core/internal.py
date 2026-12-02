"""Internal intelligence ingestion: CSV, Excel, PDF and text uploads -> chunked items for the analysis engine."""
from __future__ import annotations

import io

import pandas as pd

from db.models import InternalDoc, RawItem, Source, get_session
from core import web

CHUNK = 2500


def _table_to_text(df: pd.DataFrame, filename: str) -> str:
    df = df.dropna(how="all").fillna("")
    lines = [f"Table '{filename}': {len(df)} rows, columns: {', '.join(map(str, df.columns))}", "", "AGGREGATE PATTERNS (computed, exact counts):"]
    for col in df.columns:
        vc = df[col].astype(str).str.strip()
        vc = vc[vc != ""].value_counts()
        if 1 <= len(vc) <= 25 and vc.iloc[0] > 1:
            lines.append(f"- {col}: " + "; ".join(f"{k} = {v}" for k, v in vc.head(10).items()))
    lines += ["", "ROWS:"]
    for _, r in df.iterrows():
        lines.append("; ".join(f"{c}: {r[c]}" for c in df.columns if str(r[c]).strip()))
    return "\n".join(lines)


def parse_file(filename: str, data: bytes) -> tuple[str, str]:
    name = filename.lower()
    if name.endswith(".csv"):
        return "csv", _table_to_text(pd.read_csv(io.BytesIO(data)), filename)
    if name.endswith((".xlsx", ".xls")):
        sheets = pd.read_excel(io.BytesIO(data), sheet_name=None)
        return "excel", "\n\n".join(_table_to_text(df, f"{filename}:{sh}") for sh, df in sheets.items())
    if name.endswith(".pdf"):
        from pypdf import PdfReader

        reader = PdfReader(io.BytesIO(data))
        text = "\n".join((p.extract_text() or "") for p in reader.pages).strip()
        if len(text) < 20:
            raise ValueError(
                f"No extractable text found in '{filename}'. Scanned or image-only PDFs are not supported without OCR."
            )
        return "pdf", text
    return "text", data.decode("utf-8", errors="ignore")


def _chunks(text: str) -> list[str]:
    parts, cur = [], ""
    for line in text.splitlines():
        if len(cur) + len(line) > CHUNK and cur:
            parts.append(cur)
            cur = ""
        cur += line + "\n"
    if cur.strip():
        parts.append(cur)
    return parts


def ingest(company_id: int, filename: str, data: bytes, label: str = "") -> InternalDoc:
    kind, text = parse_file(filename, data)
    s = get_session()
    src = s.query(Source).filter(Source.company_id == company_id, Source.category == "internal").first()
    if not src:
        from core.discovery import _ensure_internal_source

        _ensure_internal_source(s, company_id)
        src = s.query(Source).filter(Source.company_id == company_id, Source.category == "internal").first()
    doc = InternalDoc(company_id=company_id, filename=filename, kind=kind, label=label, text=text[:500000])
    s.add(doc)
    s.flush()
    header = f"[Internal document: {filename}{' — ' + label if label else ''}]\n"
    for i, ch in enumerate(_chunks(text)[:40]):
        url = f"internal://doc/{doc.id}#part{i + 1}"
        s.add(RawItem(company_id=company_id, source_id=src.id, category="internal", url=url, url_norm=url,
                      title=f"{filename} (part {i + 1})", content_hash=web.sha(ch), text=header + ch, snippet=ch[:500]))
    src.items_total += 1
    s.commit()
    s.refresh(doc)
    s.close()
    return doc
