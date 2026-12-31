"""Multi-format export service (CSV, JSON, Excel XLSX, standalone HTML, PDF)."""

from __future__ import annotations

import csv
import html
import io
import json
from datetime import datetime

import xlsxwriter
from reportlab.lib import colors
from reportlab.lib.pagesizes import LETTER, landscape
from reportlab.lib.styles import ParagraphStyle, getSampleStyleSheet
from reportlab.lib.units import inch
from reportlab.platypus import Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle

from app.core.schemas import EDUCATION_LABEL, RankedCandidate, ScreeningRun
from app.services.ranker import redact_text_for_blind_mode


def _csv_safe(value: object) -> str:
    """Neutralize spreadsheet formula injection characters."""
    s = "" if value is None else str(value)
    if s and s[0] in ("=", "+", "-", "@", "\t", "\r"):
        return "'" + s
    return s


def _display_name(cand: RankedCandidate, blind: bool) -> str:
    return cand.blind_label if blind else cand.candidate_name


def _display_contact(cand: RankedCandidate, blind: bool, field: str) -> str:
    if blind:
        return "REDACTED"
    return getattr(cand.profile.contact, field, None) or ""


def _signal_map(cand: RankedCandidate) -> dict[str, float]:
    return {s.key: s.raw_score for s in cand.signals}


# ---------------------------------------------------------------------------
# CSV
# ---------------------------------------------------------------------------


def export_csv(run: ScreeningRun) -> tuple[bytes, str, str]:
    buf = io.StringIO()
    writer = csv.writer(buf)
    writer.writerow(
        [
            "Rank",
            "Candidate",
            "Filename",
            "Score",
            "Verdict",
            "Status",
            "Skills Score",
            "Similarity Score",
            "Experience Score",
            "Education Score",
            "Impact Score",
            "Years Experience",
            "Education",
            "Matched Required Skills",
            "Missing Required Skills",
            "Matched Preferred Skills",
            "Email",
            "Phone",
            "Notes",
        ]
    )
    for c in run.candidates:
        sm = _signal_map(c)
        writer.writerow(
            [
                c.rank,
                _csv_safe(_display_name(c, run.blind_mode)),
                _csv_safe(c.blind_label if run.blind_mode else c.filename),
                c.score,
                _csv_safe(c.verdict.value),
                _csv_safe(c.status.value),
                sm.get("skills", 0),
                sm.get("similarity", 0),
                sm.get("experience", 0),
                sm.get("education", 0),
                sm.get("quality", 0),
                c.profile.years_experience if c.profile.years_experience is not None else "",
                _csv_safe(EDUCATION_LABEL[c.profile.education_level]),
                _csv_safe(", ".join(c.matched_required_skills)),
                _csv_safe(", ".join(c.missing_required_skills)),
                _csv_safe(", ".join(c.matched_preferred_skills)),
                _csv_safe(_display_contact(c, run.blind_mode, "email")),
                _csv_safe(_display_contact(c, run.blind_mode, "phone")),
                _csv_safe(c.notes),
            ]
        )
    filename = f"talentrank_{run.id}.csv"
    return buf.getvalue().encode("utf-8-sig"), "text/csv; charset=utf-8", filename


# ---------------------------------------------------------------------------
# JSON
# ---------------------------------------------------------------------------


def export_json(run: ScreeningRun) -> tuple[bytes, str, str]:
    blind = run.blind_mode
    payload = {
        "run_id": run.id,
        "title": run.title,
        "job_title": run.job_title,
        "blind_mode": blind,
        "created_at": run.created_at,
        "weights_pct": run.weights.normalized_percentages(),
        "jd_requirements": {
            "required_skills": run.jd_analysis.required_skills,
            "preferred_skills": run.jd_analysis.preferred_skills,
            "min_years_experience": run.jd_analysis.min_years_experience,
            "required_education": EDUCATION_LABEL[run.jd_analysis.required_education],
        },
        "analytics": run.analytics.model_dump() if run.analytics else None,
        "candidates": [
            {
                "rank": c.rank,
                "candidate": _display_name(c, blind),
                "filename": c.blind_label if blind else c.filename,
                "score": c.score,
                "verdict": c.verdict.value,
                "status": c.status.value,
                "signals": [s.model_dump() for s in c.signals],
                "matched_required_skills": c.matched_required_skills,
                "missing_required_skills": c.missing_required_skills,
                "matched_preferred_skills": c.matched_preferred_skills,
                "bonus_skills": c.bonus_skills,
                "years_experience": c.profile.years_experience,
                "education": EDUCATION_LABEL[c.profile.education_level],
                "certifications": c.profile.certifications,
                "contact": {
                    "email": _display_contact(c, blind, "email"),
                    "phone": _display_contact(c, blind, "phone"),
                    "location": _display_contact(c, blind, "location"),
                    "linkedin": _display_contact(c, blind, "linkedin"),
                    "github": _display_contact(c, blind, "github"),
                },
                "evidence": [
                    {
                        "section": ev.section,
                        "text": redact_text_for_blind_mode(ev.text, c) if blind else ev.text,
                        "matched_terms": ev.matched_terms,
                    }
                    for ev in c.evidence
                ],
                "flags": c.flags,
                "notes": c.notes,
            }
            for c in run.candidates
        ],
    }
    data = json.dumps(payload, indent=2, ensure_ascii=False).encode("utf-8")
    return data, "application/json; charset=utf-8", f"talentrank_{run.id}.json"


# ---------------------------------------------------------------------------
# Excel (.xlsx)
# ---------------------------------------------------------------------------


def export_xlsx(run: ScreeningRun) -> tuple[bytes, str, str]:
    buf = io.BytesIO()
    wb = xlsxwriter.Workbook(buf, {"in_memory": True})

    header_fmt = wb.add_format(
        {
            "bold": True,
            "bg_color": "#0F172A",
            "font_color": "#FFFFFF",
            "border": 1,
            "valign": "vcenter",
            "text_wrap": True,
        }
    )
    score_fmt = wb.add_format({"num_format": "0.0", "align": "center", "border": 1})
    cell_fmt = wb.add_format({"border": 1, "valign": "top", "text_wrap": True})
    title_fmt = wb.add_format({"bold": True, "font_size": 15, "font_color": "#0F766E"})
    sub_fmt = wb.add_format({"font_size": 10, "font_color": "#475569"})

    # Sheet 1: Ranked Summary
    ws = wb.add_worksheet("Ranked Candidates")
    ws.write(0, 0, f"TalentRank Pro — {run.job_title}", title_fmt)
    mode_tag = "Blind Mode ON" if run.blind_mode else "Standard Screening"
    ws.write(
        1,
        0,
        f"Run: {run.title} | Candidates: {len(run.candidates)} | {mode_tag} | Exported {datetime.now().strftime('%Y-%m-%d %H:%M')}",
        sub_fmt,
    )
    headers = [
        "Rank",
        "Candidate",
        "Score",
        "Verdict",
        "Status",
        "Skills",
        "Context",
        "Experience",
        "Education",
        "Impact",
        "Exp (Yrs)",
        "Matched Required",
        "Missing Required",
        "Notes",
    ]
    for col, h in enumerate(headers):
        ws.write(3, col, h, header_fmt)

    for idx, c in enumerate(run.candidates, start=4):
        sm = _signal_map(c)
        ws.write(idx, 0, c.rank, cell_fmt)
        ws.write(idx, 1, _csv_safe(_display_name(c, run.blind_mode)), cell_fmt)
        ws.write(idx, 2, c.score, score_fmt)
        ws.write(idx, 3, c.verdict.value, cell_fmt)
        ws.write(idx, 4, c.status.value.title(), cell_fmt)
        ws.write(idx, 5, sm.get("skills", 0), score_fmt)
        ws.write(idx, 6, sm.get("similarity", 0), score_fmt)
        ws.write(idx, 7, sm.get("experience", 0), score_fmt)
        ws.write(idx, 8, sm.get("education", 0), score_fmt)
        ws.write(idx, 9, sm.get("quality", 0), score_fmt)
        ws.write(idx, 10, c.profile.years_experience if c.profile.years_experience is not None else "—", cell_fmt)
        ws.write(idx, 11, _csv_safe(", ".join(c.matched_required_skills)), cell_fmt)
        ws.write(idx, 12, _csv_safe(", ".join(c.missing_required_skills)), cell_fmt)
        ws.write(idx, 13, _csv_safe(c.notes), cell_fmt)

    last_row = max(4, 3 + len(run.candidates))
    ws.conditional_format(
        f"C5:C{last_row + 1}",
        {
            "type": "3_color_scale",
            "min_color": "#FCA5A5",
            "mid_color": "#FDE68A",
            "max_color": "#6EE7B7",
        },
    )
    widths = [6, 22, 9, 14, 12, 9, 9, 11, 10, 9, 10, 32, 28, 28]
    for col, w in enumerate(widths):
        ws.set_column(col, col, w)
    ws.freeze_panes(4, 2)

    # Sheet 2: Skill Matrix
    ws2 = wb.add_worksheet("Skill Coverage")
    skills = list(dict.fromkeys(run.jd_analysis.required_skills + run.jd_analysis.preferred_skills))
    ws2.write(0, 0, "Candidate", header_fmt)
    ws2.write(0, 1, "Score", header_fmt)
    for j, sk in enumerate(skills, start=2):
        ws2.write(0, j, sk, header_fmt)
    yes_fmt = wb.add_format({"bg_color": "#CCFBF1", "font_color": "#0F766E", "align": "center", "border": 1, "bold": True})
    no_fmt = wb.add_format({"bg_color": "#F8FAFC", "font_color": "#94A3B8", "align": "center", "border": 1})
    for i, c in enumerate(run.candidates, start=1):
        ws2.write(i, 0, _csv_safe(_display_name(c, run.blind_mode)), cell_fmt)
        ws2.write(i, 1, c.score, score_fmt)
        sk_set = set(c.profile.skills)
        for j, sk in enumerate(skills, start=2):
            if sk in sk_set:
                ws2.write(i, j, "YES", yes_fmt)
            else:
                ws2.write(i, j, "—", no_fmt)
    ws2.set_column(0, 0, 22)
    ws2.set_column(1, 1, 8)
    for j in range(2, 2 + len(skills)):
        ws2.set_column(j, j, 13)

    wb.close()
    return (
        buf.getvalue(),
        "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        f"talentrank_{run.id}.xlsx",
    )


# ---------------------------------------------------------------------------
# Standalone Styled HTML Report
# ---------------------------------------------------------------------------


def export_html(run: ScreeningRun) -> tuple[bytes, str, str]:
    esc = html.escape
    blind = run.blind_mode
    rows_html = []
    for c in run.candidates:
        sm = _signal_map(c)
        name = esc(_display_name(c, blind))
        matched = "".join(f"<span class='chip ok'>{esc(s)}</span>" for s in c.matched_required_skills[:8])
        missing = "".join(f"<span class='chip miss'>{esc(s)}</span>" for s in c.missing_required_skills[:6])
        rows_html.append(
            f"""
            <tr>
                <td class="num">#{c.rank}</td>
                <td><strong>{name}</strong><div class="sub">{esc(c.summary_line)}</div></td>
                <td class="num"><span class="score">{c.score:.1f}</span></td>
                <td><span class="badge">{esc(c.verdict.value)}</span></td>
                <td class="num">{sm.get('skills', 0):.0f}</td>
                <td class="num">{sm.get('similarity', 0):.0f}</td>
                <td class="num">{sm.get('experience', 0):.0f}</td>
                <td>{matched or '—'}</td>
                <td>{missing or '—'}</td>
            </tr>
            """
        )

    analytics = run.analytics
    avg_s = analytics.avg_score if analytics else 0
    strong_c = analytics.strong_matches if analytics else 0
    top_s = analytics.top_score if analytics else 0

    doc = f"""<!doctype html>
<html lang="en">
<head>
<meta charset="utf-8">
<title>TalentRank Pro Report — {esc(run.job_title)}</title>
<style>
  body {{ font-family: system-ui, -apple-system, Segoe UI, sans-serif; color: #0f172a; background: #f8fafc; margin: 0; padding: 32px; }}
  .wrap {{ max-width: 1120px; margin: 0 auto; background: #fff; border: 1px solid #e2e8f0; border-radius: 14px; padding: 32px; }}
  h1 {{ margin: 0 0 4px; font-size: 26px; letter-spacing: -0.02em; }}
  .meta {{ color: #475569; font-size: 13px; margin-bottom: 24px; }}
  .kpis {{ display: grid; grid-template-columns: repeat(4, 1fr); gap: 14px; margin-bottom: 24px; }}
  .kpi {{ background: #f1f5f9; border-radius: 10px; padding: 14px 16px; }}
  .kpi .lbl {{ font-size: 11px; text-transform: uppercase; letter-spacing: .06em; color: #475569; }}
  .kpi .val {{ font-size: 24px; font-weight: 700; margin-top: 4px; color: #0f766e; font-variant-numeric: tabular-nums; }}
  table {{ width: 100%; border-collapse: collapse; font-size: 13px; }}
  th, td {{ border-bottom: 1px solid #e2e8f0; padding: 10px 8px; text-align: left; vertical-align: top; }}
  th {{ font-size: 11px; text-transform: uppercase; letter-spacing: .05em; color: #475569; background: #f8fafc; }}
  .num {{ text-align: right; font-variant-numeric: tabular-nums; white-space: nowrap; }}
  .score {{ font-weight: 700; font-size: 15px; color: #0f766e; }}
  .sub {{ font-size: 11px; color: #64748b; margin-top: 3px; }}
  .badge {{ display: inline-block; padding: 2px 8px; border-radius: 99px; background: #f0fdfa; color: #0f766e; border: 1px solid #99f6e4; font-size: 11px; font-weight: 600; white-space: nowrap; }}
  .chip {{ display: inline-block; padding: 2px 6px; margin: 1px 2px 1px 0; border-radius: 5px; font-size: 11px; }}
  .chip.ok {{ background: #dcfce7; color: #166534; }}
  .chip.miss {{ background: #fee2e2; color: #991b1b; }}
  .foot {{ margin-top: 24px; font-size: 11px; color: #64748b; border-top: 1px solid #e2e8f0; padding-top: 12px; }}
  @media print {{ body {{ padding: 0; background: #fff; }} .wrap {{ border: none; }} }}
</style>
</head>
<body>
<div class="wrap">
  <h1>{esc(run.job_title)}</h1>
  <div class="meta">Run: {esc(run.title)} &bull; {'Blind Screening Mode (PII Redacted)' if blind else 'Standard Mode'} &bull; Generated {datetime.now().strftime('%Y-%m-%d %H:%M')}</div>
  <div class="kpis">
    <div class="kpi"><div class="lbl">Screened</div><div class="val">{len(run.candidates)}</div></div>
    <div class="kpi"><div class="lbl">Strong Matches</div><div class="val">{strong_c}</div></div>
    <div class="kpi"><div class="lbl">Average Score</div><div class="val">{avg_s:.1f}</div></div>
    <div class="kpi"><div class="lbl">Top Score</div><div class="val">{top_s:.1f}</div></div>
  </div>
  <table>
    <thead>
      <tr>
        <th class="num">Rank</th>
        <th>Candidate</th>
        <th class="num">Score</th>
        <th>Verdict</th>
        <th class="num">Skills</th>
        <th class="num">Context</th>
        <th class="num">Exp</th>
        <th>Matched Required</th>
        <th>Missing Required</th>
      </tr>
    </thead>
    <tbody>
      {''.join(rows_html)}
    </tbody>
  </table>
  <div class="foot">Generated by TalentRank Pro (RSARS v2) &bull; Weights: {esc(str(run.weights.normalized_percentages()))}</div>
</div>
</body>
</html>"""
    return doc.encode("utf-8"), "text/html; charset=utf-8", f"talentrank_{run.id}.html"


# ---------------------------------------------------------------------------
# Executive PDF Report
# ---------------------------------------------------------------------------


def export_pdf(run: ScreeningRun) -> tuple[bytes, str, str]:
    buf = io.BytesIO()
    doc = SimpleDocTemplate(
        buf,
        pagesize=landscape(LETTER),
        leftMargin=0.45 * inch,
        rightMargin=0.45 * inch,
        topMargin=0.45 * inch,
        bottomMargin=0.45 * inch,
    )
    styles = getSampleStyleSheet()
    title_s = ParagraphStyle("T", parent=styles["Title"], fontSize=18, textColor=colors.HexColor("#0F172A"), alignment=0, spaceAfter=3)
    meta_s = ParagraphStyle("M", parent=styles["Normal"], fontSize=9, textColor=colors.HexColor("#475569"), spaceAfter=12)
    cell_s = ParagraphStyle("C", parent=styles["Normal"], fontSize=7.5, leading=9.5)
    head_s = ParagraphStyle("H", parent=styles["Normal"], fontSize=7.5, textColor=colors.white, fontName="Helvetica-Bold")

    esc = html.escape
    blind = run.blind_mode
    analytics = run.analytics
    mode_lbl = "Blind Mode (PII Redacted)" if blind else "Standard Screening"

    story = [
        Paragraph(f"TalentRank Pro — {esc(run.job_title)}", title_s),
        Paragraph(
            f"Run: {esc(run.title)} | {mode_lbl} | Candidates: {len(run.candidates)} | "
            f"Strong Matches: {analytics.strong_matches if analytics else 0} | "
            f"Avg Score: {analytics.avg_score if analytics else 0:.1f} | "
            f"Exported: {datetime.now().strftime('%Y-%m-%d %H:%M')}",
            meta_s,
        ),
    ]

    table_data = [
        [
            Paragraph(h, head_s)
            for h in ("Rank", "Candidate", "Score", "Verdict", "Skills", "Context", "Exp", "Matched Required", "Missing Required")
        ]
    ]
    for c in run.candidates:
        sm = _signal_map(c)
        table_data.append(
            [
                Paragraph(f"#{c.rank}", cell_s),
                Paragraph(esc(_display_name(c, blind)), cell_s),
                Paragraph(f"<b>{c.score:.1f}</b>", cell_s),
                Paragraph(esc(c.verdict.value), cell_s),
                Paragraph(f"{sm.get('skills', 0):.0f}", cell_s),
                Paragraph(f"{sm.get('similarity', 0):.0f}", cell_s),
                Paragraph(f"{sm.get('experience', 0):.0f}", cell_s),
                Paragraph(esc(", ".join(c.matched_required_skills[:8]) or "—"), cell_s),
                Paragraph(esc(", ".join(c.missing_required_skills[:6]) or "—"), cell_s),
            ]
        )

    col_widths = [0.45 * inch, 1.35 * inch, 0.58 * inch, 0.92 * inch, 0.52 * inch, 0.56 * inch, 0.45 * inch, 2.65 * inch, 2.52 * inch]
    tbl = Table(table_data, colWidths=col_widths, repeatRows=1)
    tbl.setStyle(
        TableStyle(
            [
                ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#0F172A")),
                ("TEXTCOLOR", (0, 0), (-1, 0), colors.white),
                ("ROWBACKGROUNDS", (0, 1), (-1, -1), [colors.white, colors.HexColor("#F8FAFC")]),
                ("GRID", (0, 0), (-1, -1), 0.35, colors.HexColor("#CBD5E1")),
                ("VALIGN", (0, 0), (-1, -1), "TOP"),
                ("TOPPADDING", (0, 0), (-1, -1), 5),
                ("BOTTOMPADDING", (0, 0), (-1, -1), 5),
            ]
        )
    )
    story.append(tbl)
    story.append(Spacer(1, 10))
    story.append(
        Paragraph(
            f"Signal Weights (%): {esc(str(run.weights.normalized_percentages()))} — Generated by TalentRank Pro (RSARS v2).",
            meta_s,
        )
    )
    doc.build(story)
    return buf.getvalue(), "application/pdf", f"talentrank_{run.id}.pdf"
