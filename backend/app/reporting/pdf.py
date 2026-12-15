"""ReportLab multi-page PDF research report renderer with all 18 canonical sections and mode grouping."""

from __future__ import annotations

from pathlib import Path
from typing import Any
from xml.sax.saxutils import escape

from reportlab.lib import colors
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import ParagraphStyle, getSampleStyleSheet
from reportlab.lib.units import mm
from reportlab.platypus import (
    Image,
    Paragraph,
    SimpleDocTemplate,
    Spacer,
    Table,
    TableStyle,
)

_NAVY = colors.HexColor("#0f172a")
_SLATE_DARK = colors.HexColor("#1e293b")
_SLATE_MID = colors.HexColor("#475569")
_SLATE_LIGHT = colors.HexColor("#e2e8f0")
_ROW_ALT = colors.HexColor("#f8fafc")
_CYAN = colors.HexColor("#0891b2")

_MODE_BADGE_COLORS: dict[str, str] = {
    "REAL": "#059669",
    "SIMULATED": "#d97706",
    "INFERRED": "#7c3aed",
    "METADATA": "#0284c7",
}


def _esc(value: Any) -> str:
    return escape(str(value if value is not None else "—"))


def _badge_html(mode_group: str) -> str:
    color = _MODE_BADGE_COLORS.get(mode_group, "#475569")
    return f'<font color="{color}"><b>[{_esc(mode_group)}]</b></font>'


def _make_table(headers: list[str], rows: list[list[Any]], col_widths: list[float] | None = None) -> Table:
    cell_style = ParagraphStyle(
        "OnyxCell",
        fontName="Helvetica",
        fontSize=7.5,
        leading=9.5,
        textColor=_NAVY,
    )
    hdr_style = ParagraphStyle(
        "OnyxHdr",
        fontName="Helvetica-Bold",
        fontSize=7.5,
        leading=9.5,
        textColor=colors.white,
    )
    data = [[Paragraph(_esc(h), hdr_style) for h in headers]]
    for row in rows:
        data.append([Paragraph(_esc(c), cell_style) for c in row])

    tbl = Table(data, colWidths=col_widths, repeatRows=1)
    tbl.setStyle(
        TableStyle(
            [
                ("BACKGROUND", (0, 0), (-1, 0), _SLATE_DARK),
                ("ROWBACKGROUNDS", (0, 1), (-1, -1), [colors.white, _ROW_ALT]),
                ("GRID", (0, 0), (-1, -1), 0.4, _SLATE_LIGHT),
                ("VALIGN", (0, 0), (-1, -1), "TOP"),
                ("LEFTPADDING", (0, 0), (-1, -1), 5),
                ("RIGHTPADDING", (0, 0), (-1, -1), 5),
                ("TOPPADDING", (0, 0), (-1, -1), 4),
                ("BOTTOMPADDING", (0, 0), (-1, -1), 4),
            ]
        )
    )
    return tbl


def render_report_pdf(document: dict[str, Any], out_path: Path) -> int:
    """Render the complete 18-section ONYX research report PDF via ReportLab + matplotlib figures."""
    out_path.parent.mkdir(parents=True, exist_ok=True)
    doc = SimpleDocTemplate(
        str(out_path),
        pagesize=A4,
        leftMargin=16 * mm,
        rightMargin=16 * mm,
        topMargin=18 * mm,
        bottomMargin=16 * mm,
        title=str(document.get("title", "ONYX Research Report")),
        author="ONYX Research Platform",
    )

    styles = getSampleStyleSheet()
    title_style = ParagraphStyle(
        "OnyxTitle",
        parent=styles["Title"],
        fontName="Helvetica-Bold",
        fontSize=16,
        leading=20,
        textColor=_NAVY,
        spaceAfter=6,
    )
    subtitle_style = ParagraphStyle(
        "OnyxSubtitle",
        parent=styles["Normal"],
        fontName="Helvetica",
        fontSize=9,
        leading=12,
        textColor=_SLATE_MID,
        spaceAfter=10,
    )
    h2_style = ParagraphStyle(
        "OnyxH2",
        parent=styles["Heading2"],
        fontName="Helvetica-Bold",
        fontSize=11,
        leading=14,
        textColor=_NAVY,
        spaceBefore=10,
        spaceAfter=4,
    )
    body_style = ParagraphStyle(
        "OnyxBody",
        parent=styles["Normal"],
        fontName="Helvetica",
        fontSize=8.5,
        leading=11.5,
        textColor=_NAVY,
        spaceAfter=4,
    )
    mono_style = ParagraphStyle(
        "OnyxMono",
        parent=styles["Code"],
        fontName="Courier",
        fontSize=7.2,
        leading=9.5,
        textColor=_SLATE_DARK,
        backColor=_ROW_ALT,
        leftIndent=4,
        rightIndent=4,
        spaceAfter=4,
    )

    story: list[Any] = []
    usable_w = A4[0] - 32 * mm

    # Header Banner
    story.append(Paragraph(_esc(document["title"]), title_style))
    story.append(
        Paragraph(
            f"Report ID: <b>{_esc(document['report_id'])}</b> · Schema v{_esc(document['schema_version'])} · "
            f"Generated: {_esc(document['generated_at'])} · Runs: {_esc(', '.join(document['run_ids']))}",
            subtitle_style,
        )
    )
    story.append(
        Paragraph(
            "Provenance Legend: "
            f"{_badge_html('REAL')} Direct Tor/kernel/probe/capture measurements · "
            f"{_badge_html('SIMULATED')} Modelled adversary/simulation artefacts · "
            f"{_badge_html('INFERRED')} Statistical estimates, CIs, and comparisons · "
            f"{_badge_html('METADATA')} Experiment definitions and validity context",
            body_style,
        )
    )
    story.append(Spacer(1, 4))

    # Mode-Grouped Section Overview Table
    mg = document.get("mode_grouping") or {}
    mg_rows = [
        ["REAL (Direct Lab Observations)", ", ".join(mg.get("REAL", [])) or "—"],
        ["SIMULATED (Models & Designations)", ", ".join(mg.get("SIMULATED", [])) or "—"],
        ["INFERRED (Statistics, Figures & Conclusions)", ", ".join(mg.get("INFERRED", [])) or "—"],
        ["METADATA (Identification, Methodology & Validity)", ", ".join(mg.get("METADATA", [])) or "—"],
    ]
    story.append(
        _make_table(
            ["Provenance Mode Group", "Sections Grouped Under Mode"],
            mg_rows,
            [usable_w * 0.34, usable_w * 0.66],
        )
    )
    story.append(Spacer(1, 6))

    # Render all 18 canonical sections in strict order
    for sec in document["sections"]:
        sid = str(sec["id"])
        sec_title = str(sec["title"])
        mode_group = str(sec["mode_group"])
        content = sec.get("content") or {}

        story.append(Paragraph(f"{_esc(sec_title)} &nbsp; {_badge_html(mode_group)}", h2_style))

        if sid == "title":
            story.append(Paragraph(_esc(content.get("summary", "")), body_style))
            story.append(
                Paragraph(
                    f"<b>Private Lab Notice:</b> {_esc(content.get('lab_scope_notice', ''))}",
                    body_style,
                )
            )

        elif sid == "experiment_id":
            run_rows = [
                [
                    r.get("run_id"),
                    r.get("experiment_id"),
                    f"v{r.get('experiment_version')}",
                    f"{r.get('repetition')}/{r.get('total_repetitions')}",
                    r.get("seed"),
                    r.get("status"),
                    r.get("cleanup_status"),
                ]
                for r in content.get("runs", [])
            ]
            if run_rows:
                story.append(
                    _make_table(
                        ["Run ID", "Experiment ID", "Ver", "Rep", "Seed", "Status", "Cleanup"],
                        run_rows,
                        [
                            usable_w * 0.22,
                            usable_w * 0.22,
                            usable_w * 0.07,
                            usable_w * 0.08,
                            usable_w * 0.13,
                            usable_w * 0.16,
                            usable_w * 0.12,
                        ],
                    )
                )
            story.append(
                Paragraph(
                    f"Catalogue Refs: {_esc(', '.join(content.get('catalogue_refs', []) or ['custom']))} · "
                    f"Git Commit: {_esc(content.get('git_commit'))} · "
                    f"pip freeze SHA-256: {_esc(str(content.get('pip_freeze_sha256') or 'n/a')[:16])}…",
                    mono_style,
                )
            )

        elif sid == "objective":
            for item in content.get("objectives", []):
                story.append(
                    Paragraph(
                        f"<b>{_esc(item.get('experiment_name'))}:</b> {_esc(item.get('objective'))}",
                        body_style,
                    )
                )
                if item.get("description"):
                    story.append(Paragraph(_esc(item.get("description")), body_style))

        elif sid == "topology":
            topo_sha_short = _esc(str(content.get("sha256") or "n/a")[:16])
            story.append(
                Paragraph(
                    f"Topology: <b>{_esc(content.get('name'))}</b> "
                    f"(ID: {_esc(content.get('topology_id'))}, "
                    f"Rev: v{_esc(content.get('revision'))}, "
                    f"Backend: {_esc(content.get('tor_backend'))}, "
                    f"CIDR: {_esc(content.get('lab_cidr'))}, "
                    f"SHA-256: {topo_sha_short}…)",
                    body_style,
                )
            )
            diag = content.get("diagram")
            if isinstance(diag, dict) and diag.get("path") and Path(diag["path"]).exists():
                story.append(Image(diag["path"], width=usable_w, height=usable_w * 0.5))
                story.append(Spacer(1, 3))
            node_rows = [
                [n.get("name"), n.get("kind"), n.get("execution"), ", ".join(n.get("tags", [])) or "—"]
                for n in (content.get("nodes") or [])[:24]
            ]
            if node_rows:
                story.append(
                    _make_table(
                        ["Node Name", "Kind", "Execution", "Tags"],
                        node_rows,
                        [usable_w * 0.25, usable_w * 0.28, usable_w * 0.22, usable_w * 0.25],
                    )
                )

        elif sid == "infrastructure":
            env = content.get("environment") or {}
            env_rows = [
                [
                    "Deployment Mode",
                    env.get("deployment", "unknown"),
                    "Resource Profile",
                    env.get("profile", "unknown"),
                ],
                [
                    "Tor Version",
                    env.get("tor_version", "unknown"),
                    "obfs4 Version",
                    env.get("obfs4_version", "n/a"),
                ],
                [
                    "Kernel / OS",
                    f"{env.get('kernel', 'unknown')} ({env.get('os', 'linux')})",
                    "Python",
                    env.get("python", "unknown"),
                ],
                [
                    "Host CPU / RAM",
                    f"{env.get('host_cpu_count', '?')} cores / {env.get('host_ram_total_mib', '?')} MiB",
                    "TCP CC",
                    env.get("tcp_congestion_control", "unknown"),
                ],
                [
                    "Offload Policy",
                    env.get("offload_policy", "recorded per capture"),
                    "Git Commit",
                    env.get("git_commit", "unknown"),
                ],
            ]
            story.append(
                _make_table(
                    ["Parameter", "Value", "Parameter", "Value"],
                    env_rows,
                    [usable_w * 0.2, usable_w * 0.3, usable_w * 0.2, usable_w * 0.3],
                )
            )

        elif sid == "tor_configuration":
            story.append(Paragraph(_esc(content.get("summary", "")), body_style))
            devs = content.get("default_deviations") or []
            if devs:
                dev_rows = [[d.get("option"), d.get("value"), d.get("reason")] for d in devs]
                story.append(
                    _make_table(
                        ["Tor Option", "Lab Value", "Deviation Rationale"],
                        dev_rows,
                        [usable_w * 0.28, usable_w * 0.18, usable_w * 0.54],
                    )
                )
            thashes = content.get("torrc_hashes") or {}
            if thashes:
                hrows = [[k, str(v)[:32] + "…"] for k, v in list(thashes.items())[:12]]
                story.append(Spacer(1, 3))
                story.append(
                    _make_table(
                        ["Tor Node", "Redacted torrc SHA-256"], hrows, [usable_w * 0.35, usable_w * 0.65]
                    )
                )

        elif sid == "network_conditions":
            cond_rows = [
                [
                    c.get("run_id"),
                    c.get("phase"),
                    "Yes" if c.get("conditions_emulated") else "No",
                    c.get("summary"),
                ]
                for c in content.get("phase_conditions", [])
            ]
            if cond_rows:
                story.append(
                    _make_table(
                        ["Run ID", "Phase", "Emulated", "Active tc/netem/tbf Conditions"],
                        cond_rows,
                        [usable_w * 0.22, usable_w * 0.2, usable_w * 0.1, usable_w * 0.48],
                    )
                )
            else:
                story.append(
                    Paragraph(
                        "No emulated link conditions were configured across the selected run phases.",
                        body_style,
                    )
                )

        elif sid == "adversary_model":
            profs = content.get("profiles") or []
            if profs:
                prows = [
                    [
                        p.get("id"),
                        p.get("name"),
                        ", ".join(p.get("allowed_vantages", [])) or "none",
                        p.get("scope", "local_lab"),
                    ]
                    for p in profs
                ]
                story.append(
                    _make_table(
                        ["Profile ID", "Name", "Allowed Vantages", "Scope"],
                        prows,
                        [usable_w * 0.24, usable_w * 0.24, usable_w * 0.34, usable_w * 0.18],
                    )
                )
            else:
                story.append(
                    Paragraph(
                        "No active adversary profile was attached to the selected runs "
                        "(benign baseline / performance study).",
                        body_style,
                    )
                )

        elif sid == "attack_scenario":
            atks = content.get("attacks") or []
            if atks:
                arows = [
                    [
                        a.get("id"),
                        a.get("scenario_id"),
                        a.get("name"),
                        a.get("mode"),
                        a.get("status"),
                        "Yes" if a.get("watchdog_tripped") else "No",
                    ]
                    for a in atks
                ]
                story.append(
                    _make_table(
                        ["Attack ID", "Scenario", "Name", "Mode", "Status", "Watchdog"],
                        arows,
                        [
                            usable_w * 0.22,
                            usable_w * 0.1,
                            usable_w * 0.28,
                            usable_w * 0.12,
                            usable_w * 0.16,
                            usable_w * 0.12,
                        ],
                    )
                )
            else:
                story.append(
                    Paragraph("No active attack scenarios were executed in the selected runs.", body_style)
                )

        elif sid == "defence_configuration":
            defs = content.get("defences") or []
            if defs:
                drows = [
                    [
                        d.get("id"),
                        d.get("kind"),
                        d.get("origin"),
                        d.get("status"),
                        "Yes" if d.get("reversal_verified") else "No",
                    ]
                    for d in defs
                ]
                story.append(
                    _make_table(
                        ["Defence ID", "Kind", "Origin (Tor vs ONYX)", "Status", "Reversal Verified"],
                        drows,
                        [usable_w * 0.22, usable_w * 0.22, usable_w * 0.24, usable_w * 0.16, usable_w * 0.16],
                    )
                )
            else:
                story.append(
                    Paragraph(
                        "No active defensive countermeasures were activated in the selected runs.", body_style
                    )
                )

        elif sid == "methodology":
            for line in content.get("principles", []):
                story.append(Paragraph(f"• {_esc(line)}", body_style))

        elif sid == "observations":
            ev_rows = [
                [
                    f"#{e.get('seq')}",
                    e.get("event_type"),
                    e.get("phase") or "—",
                    str(e.get("mode", "")).upper(),
                    e.get("source"),
                    str(e.get("timestamp", ""))[:23],
                ]
                for e in (content.get("events_excerpt") or [])[:25]
            ]
            if ev_rows:
                story.append(
                    _make_table(
                        ["Seq", "Event Type", "Phase", "Mode", "Source", "UTC Timestamp"],
                        ev_rows,
                        [
                            usable_w * 0.08,
                            usable_w * 0.28,
                            usable_w * 0.15,
                            usable_w * 0.11,
                            usable_w * 0.18,
                            usable_w * 0.2,
                        ],
                    )
                )
            else:
                story.append(Paragraph("No recorded events matched the selected runs.", body_style))

        elif sid == "packet_analysis":
            caps = content.get("captures") or []
            if caps:
                crows = [
                    [
                        c.get("capture_id"),
                        c.get("vantage"),
                        c.get("format"),
                        c.get("packets"),
                        c.get("size_bytes"),
                        str(c.get("sha256") or "n/a")[:16] + "…",
                        "VERIFIED" if c.get("verified") else "MISSING",
                    ]
                    for c in caps
                ]
                story.append(
                    _make_table(
                        ["Capture ID", "Vantage", "Fmt", "Packets", "Bytes", "SHA-256", "Integrity"],
                        crows,
                        [
                            usable_w * 0.22,
                            usable_w * 0.15,
                            usable_w * 0.1,
                            usable_w * 0.1,
                            usable_w * 0.11,
                            usable_w * 0.2,
                            usable_w * 0.12,
                        ],
                    )
                )
            else:
                story.append(
                    Paragraph("No PCAP/PCAPNG captures were attached to the selected runs.", body_style)
                )

        elif sid == "performance_measurements":
            mrows = [
                [
                    m.get("run_label"),
                    m.get("phase"),
                    m.get("metric"),
                    m.get("unit"),
                    m.get("n"),
                    f"{m['mean']:.3f}" if isinstance(m.get("mean"), (int, float)) else "—",
                    f"{m['median']:.3f}" if isinstance(m.get("median"), (int, float)) else "—",
                    f"{m['p95']:.3f}" if isinstance(m.get("p95"), (int, float)) else "—",
                    "Yes" if m.get("conditions_emulated") else "No",
                ]
                for m in (content.get("phase_metrics") or [])[:40]
            ]
            if mrows:
                story.append(
                    _make_table(
                        ["Run", "Phase", "Metric", "Unit", "n", "Mean", "Median", "p95", "Emul."],
                        mrows,
                        [
                            usable_w * 0.14,
                            usable_w * 0.16,
                            usable_w * 0.16,
                            usable_w * 0.07,
                            usable_w * 0.06,
                            usable_w * 0.11,
                            usable_w * 0.11,
                            usable_w * 0.11,
                            usable_w * 0.08,
                        ],
                    )
                )
            else:
                story.append(
                    Paragraph(
                        "No quantitative performance measurements were recorded for the selected runs.",
                        body_style,
                    )
                )

        elif sid == "statistical_results":
            srows = [
                [
                    s.get("run_label"),
                    s.get("metric"),
                    s.get("n"),
                    f"{s['mean']:.3f}" if isinstance(s.get("mean"), (int, float)) else "—",
                    f"{s['std']:.3f}" if isinstance(s.get("std"), (int, float)) else "—",
                    f"[{s['ci_95'][0]:.3f}, {s['ci_95'][1]:.3f}]"
                    if isinstance(s.get("ci_95"), list) and len(s["ci_95"]) == 2
                    else "—",
                ]
                for s in (content.get("metric_cis") or [])[:30]
            ]
            if srows:
                story.append(
                    _make_table(
                        ["Run", "Metric", "n", "Mean", "SD (ddof=1)", "95% CI (Bootstrap/t)"],
                        srows,
                        [
                            usable_w * 0.18,
                            usable_w * 0.2,
                            usable_w * 0.08,
                            usable_w * 0.14,
                            usable_w * 0.14,
                            usable_w * 0.26,
                        ],
                    )
                )
            pw = content.get("pairwise_comparisons") or []
            if pw:
                story.append(Spacer(1, 4))
                prows = [
                    [
                        f"{p['run_a'][-8:]} vs {p['run_b'][-8:]}",
                        p.get("metric"),
                        f"{p['delta_mean']:.3f}" if isinstance(p.get("delta_mean"), (int, float)) else "—",
                        f"{p['cliffs_delta']:.3f}"
                        if isinstance(p.get("cliffs_delta"), (int, float))
                        else "—",
                        f"{p['cohens_d']:.3f}" if isinstance(p.get("cohens_d"), (int, float)) else "—",
                        f"{p['holm_adjusted_p']:.4f}"
                        if isinstance(p.get("holm_adjusted_p"), (int, float))
                        else "—",
                    ]
                    for p in pw[:20]
                ]
                story.append(
                    _make_table(
                        ["Run Pair", "Metric", "Delta Mean", "Cliff's d", "Cohen's d", "Holm Adj. p"],
                        prows,
                        [
                            usable_w * 0.24,
                            usable_w * 0.18,
                            usable_w * 0.15,
                            usable_w * 0.14,
                            usable_w * 0.14,
                            usable_w * 0.15,
                        ],
                    )
                )
            if not srows and not pw:
                story.append(
                    Paragraph("Insufficient samples (n < 2) for statistical interval estimation.", body_style)
                )

        elif sid == "figures":
            figs = content.get("figures") or []
            rendered_any = False
            for fig in figs:
                fpath = fig.get("path")
                if fpath and Path(fpath).exists():
                    fig_badge = _badge_html(str(fig.get("mode", "INFERRED")))
                    story.append(
                        Paragraph(
                            f"<b>{_esc(fig.get('title'))}</b> {fig_badge}",
                            body_style,
                        )
                    )
                    story.append(Image(fpath, width=usable_w, height=usable_w * 0.45))
                    story.append(
                        Paragraph(f"Figure SHA-256: {_esc(str(fig.get('sha256') or '')[:32])}…", mono_style)
                    )
                    story.append(Spacer(1, 4))
                    rendered_any = True
            if not rendered_any:
                story.append(
                    Paragraph(
                        "No quantitative plots were generated because fewer than 2 samples "
                        "were present.",
                        body_style,
                    )
                )

        elif sid == "limitations":
            for pillar, text in (content.get("validity_pillars") or {}).items():
                story.append(Paragraph(f"<b>{_esc(pillar)}:</b> {_esc(text)}", body_style))
            for lim in content.get("scenario_limitations") or []:
                story.append(Paragraph(f"• {_esc(lim)}", body_style))
            for warn in content.get("host_warnings") or []:
                story.append(Paragraph(f"<b>Warning:</b> {_esc(warn)}", body_style))

        elif sid == "conclusions":
            for item in content.get("statements") or []:
                story.append(Paragraph(f"• {_esc(item)}", body_style))

        story.append(Spacer(1, 4))

    def _footer(canvas: Any, doc_obj: Any) -> None:
        canvas.saveState()
        canvas.setFont("Helvetica", 7.5)
        canvas.setFillColor(_SLATE_MID)
        canvas.drawString(
            16 * mm,
            10 * mm,
            f"ONYX Research Report · {document['report_id']} · Private Laboratory Environment Only",
        )
        canvas.drawRightString(A4[0] - 16 * mm, 10 * mm, f"Page {doc_obj.page}")
        canvas.restoreState()

    doc.build(story, onFirstPage=_footer, onLaterPages=_footer)
    return out_path.stat().st_size
