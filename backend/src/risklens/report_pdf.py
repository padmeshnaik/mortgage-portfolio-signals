"""Print layout for aggregate synthetic reports. No file paths from callers."""

from io import BytesIO
from pathlib import Path
from threading import Lock
from xml.sax.saxutils import escape

import reportlab
from reportlab.graphics.shapes import Drawing, Line, Rect, String
from reportlab.lib import colors
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import ParagraphStyle
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.cidfonts import UnicodeCIDFont
from reportlab.pdfbase.ttfonts import TTFont
from reportlab.platypus import (
    PageBreak,
    Paragraph,
    SimpleDocTemplate,
    Spacer,
    Table,
    TableStyle,
)

from .reports import Manifest, ReportRun

NAVY = colors.HexColor("#142B47")
TEAL = colors.HexColor("#08776F")
WIDTH = A4[0] - 80
_LOCK = Lock()


def _fonts() -> None:
    fonts = Path(reportlab.__file__).parent / "fonts"
    for name, file in [("Vera", "Vera.ttf"), ("VeraBold", "VeraBd.ttf")]:
        if name not in pdfmetrics.getRegisteredFontNames():
            pdfmetrics.registerFont(TTFont(name, str(fonts / file)))
    if "STSong-Light" not in pdfmetrics.getRegisteredFontNames():
        pdfmetrics.registerFont(UnicodeCIDFont("STSong-Light"))


def _text(value: object) -> str:
    # Never interpret a label or identifier as ReportLab paragraph markup.
    text = "Unavailable" if value is None else str(value)
    return "".join(
        f'<font name="STSong-Light">{ch}</font>'
        if "\u3400" <= ch <= "\u9fff"
        else escape(ch)
        for ch in text
    )


def _p(
    value: object, size: int = 9, bold: bool = False, white: bool = False
) -> Paragraph:
    return Paragraph(
        _text(value),
        ParagraphStyle(
            "report",
            fontName="VeraBold" if bold else "Vera",
            fontSize=size,
            leading=size * 1.42,
            splitLongWords=True,
            textColor=colors.white if white else NAVY,
        ),
    )


def _table(head: list[str], rows: list[list], widths: list[int]) -> Table:
    cells = [[_p(label, 8, True, True) for label in head]]
    cells.extend([_p(value, 8) for value in row] for row in rows)
    return Table(
        cells,
        colWidths=[WIDTH * w / sum(widths) for w in widths],
        repeatRows=1,
        splitInRow=1,
        style=TableStyle(
            [
                ("BACKGROUND", (0, 0), (-1, 0), NAVY),
                (
                    "ROWBACKGROUNDS",
                    (0, 1),
                    (-1, -1),
                    [colors.white, colors.HexColor("#EFF5F7")],
                ),
                ("VALIGN", (0, 0), (-1, -1), "TOP"),
                ("TOPPADDING", (0, 0), (-1, -1), 6),
                ("BOTTOMPADDING", (0, 0), (-1, -1), 6),
            ]
        ),
    )


def _usd(cents: int | None) -> str:
    if cents is None:
        return "Unavailable"
    return ("-" if cents < 0 else "") + f"${abs(cents) // 100:,}.{abs(cents) % 100:02}"


def _pct(value: float | None) -> str:
    return "Unavailable" if value is None else f"{value:.2f}%"


def _chart(run: ReportRun) -> Drawing:
    values = [m.metrics.selected_net_loss_cents for m in run.methods]
    lo, hi = min(0, *values), max(0, *values)
    scale = 230 / max(hi - lo, 1)
    zero = 128 - lo * scale
    height = 23 * len(values) + 16
    graph = Drawing(WIDTH, height)
    graph.add(Line(zero, 14, zero, height, strokeColor=NAVY, strokeWidth=0.6))
    graph.add(String(zero, 3, "$0", fontName="Vera", fontSize=8, textAnchor="middle"))
    for i, m in enumerate(run.methods):
        y = height - 18 - i * 23
        value = values[i]
        graph.add(
            String(
                0,
                y,
                m.method.replace("_", " ").title(),
                fontName="Vera",
                fontSize=9,
                fillColor=NAVY,
            )
        )
        graph.add(
            Rect(
                min(zero, zero + scale * value),
                y - 2,
                abs(value) * scale,
                12,
                fillColor=TEAL if value >= 0 else colors.HexColor("#AD5236"),
                strokeColor=None,
            )
        )
        graph.add(
            String(
                WIDTH - 2,
                y,
                _usd(value),
                fontName="VeraBold",
                fontSize=9,
                fillColor=NAVY,
                textAnchor="end",
            )
        )
    return graph


def _footer(canvas, doc) -> None:
    canvas.setFillColor(NAVY)
    canvas.setFont("VeraBold", 9)
    canvas.drawString(
        40, A4[1] - 34, "Mortgage Portfolio Signals    /    SYNTHETIC RESEARCH"
    )
    canvas.setFont("Vera", 8)
    canvas.drawString(40, 26, "Retrospective   •   Aggregate results only")
    canvas.drawRightString(A4[0] - 40, 26, f"Page {doc.page}")


def _label(value: str) -> str:
    return "Synthetic release v1" if value == "risklens-synthetic-v1" else value


def _run_pages(run: ReportRun, side: str) -> list:
    p = run.parameters
    policy = p.availability
    if not policy:
        raise ValueError("Missing evaluation metadata")
    gap = Spacer(1, 12)
    flow = [
        _p(
            f"Run {side}   /   December {p.snapshot_month[:4]}"
            if p.snapshot_month.endswith("12")
            else f"Run {side}   /   {p.snapshot_month}",
            18,
            True,
        ),
        _p(p.run_id),
        gap,
        _p(
            f"{_label(run.release)}  •  Vintage {p.vintage}  •  {p.dpd} DPD  •  "
            f"Minimum {p.min_active} active loans  •  K {p.k} of {p.population}"
        ),
        _p(
            f"Outcomes {p.outcome_start} – {p.outcome_end}  •  "
            f"Disclosed total {_usd(p.total_net_loss_cents)}  •  "
            f"Unknown principal {_usd(run.unknown_balance_cents)}"
        ),
        gap,
        _p(
            f"Performance cutoff {policy.performance_cutoff}  •  "
            f"Disclosure required through {policy.required_through}"
        ),
        _p(
            (
                "Legacy exception • insufficient disclosure time. "
                if policy.legacy_exception
                else ""
            )
            + (
                "Retrospective compatibility • historical availability unverified."
                if not policy.information_cutoff
                else f"Synthetic information cutoff {policy.information_cutoff}"
            )
        ),
        gap,
        _p("Selected signed net loss (USD)", 12, True),
        _chart(run),
        gap,
        _table(
            ["Method", "Capture", "Exposure (USD)", "Unknown share", "Disclosure"],
            [
                [
                    m.method.replace("_", " ").title(),
                    _pct(m.metrics.capture_pct),
                    _usd(m.metrics.selected_balance_cents),
                    _pct(m.metrics.unknown_share_pct),
                    _pct(m.metrics.disclosure_pct),
                ]
                for m in run.methods
            ],
            [23, 15, 25, 19, 18],
        ),
        gap,
        _p("Frozen selections in rank order", 11, True),
    ]
    rows = [
        [m.method.replace("_", " ").title(), rank, key]
        for m in run.methods
        for rank, key in enumerate(m.selected, 1)
    ]
    flow.extend(
        [
            _table(
                ["Ranking method", "Rank", "State-vintage portfolio"],
                rows,
                [26, 12, 62],
            ),
            gap,
            _p(
                f"Eligible loans {run.eligible_loans:,}  •  Distinct exclusions "
                f"{run.excluded if run.excluded is not None else 'unavailable'}"
            ),
            _p(f"{run.engine_version}   /   {run.source_revision}"),
            _p(f"Result hash {run.result_hash}"),
            _p(f"Published {run.finished_at.isoformat()}"),
        ]
    )
    if run.capture_unavailable_reason:
        flow.append(_p(run.capture_unavailable_reason))
    return flow


def printable(manifest: Manifest) -> bytes:
    # ReportLab's dynamic TrueType subsets share font registry state.
    with _LOCK:
        _fonts()
        out = BytesIO()
        doc = SimpleDocTemplate(
            out,
            pagesize=A4,
            leftMargin=40,
            rightMargin=40,
            topMargin=56,
            bottomMargin=46,
            title="Mortgage Portfolio Signals | Synthetic run report",
            author="Mortgage Portfolio Signals",
            invariant=1,
        )
        story = []
        pair = manifest.comparison
        if pair:
            story.extend(
                [
                    _p("Run comparison    /    A and B", 18, True),
                    _p("A   " + manifest.runs[0].parameters.run_id),
                    _p("B   " + manifest.runs[1].parameters.run_id),
                    _p(
                        f"Disclosed totals     A {_usd(pair.denominator_a_cents)}"
                        f"     B {_usd(pair.denominator_b_cents)}"
                    ),
                    Spacer(1, 10),
                ]
            )
            story.extend(_p(warning) for warning in pair.warnings)
            story.append(Spacer(1, 12))
            if pair.changes:
                story.append(
                    _table(
                        ["Changed setting or input", "A", "B"],
                        [[c.field, _label(c.a), _label(c.b)] for c in pair.changes],
                        [24, 38, 38],
                    )
                )
            else:
                story.append(_p("No configuration changes."))
            story.extend(
                [
                    Spacer(1, 14),
                    _p("Selection overlap by method", 12, True),
                    _table(
                        ["Method", "Shared", "Share of A", "Share of B"],
                        [
                            [
                                o.method_a.replace("_", " ").title(),
                                o.shared,
                                _pct(o.share_a_pct),
                                _pct(o.share_b_pct),
                            ]
                            for o in pair.overlap
                        ],
                        [34, 16, 25, 25],
                    ),
                    PageBreak(),
                ]
            )
        for i, run in enumerate(manifest.runs):
            if i:
                story.append(PageBreak())
            story.extend(_run_pages(run, "AB"[i]))
        story.extend([Spacer(1, 14), _p("Interpretation", 11, True)])
        story.extend(_p(c) for c in manifest.caveats)
        doc.build(story, onFirstPage=_footer, onLaterPages=_footer)
        return out.getvalue()
