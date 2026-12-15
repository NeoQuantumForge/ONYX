"""Headless matplotlib figure renderer for ONYX PDF and JSON research reports."""

from __future__ import annotations

import hashlib
import math
import os
import tempfile
from pathlib import Path
from typing import Any

import matplotlib

# Ensure matplotlib writes config/cache strictly to temp dir (safe under Docker read_only rootfs).
_mpl_dir = Path(os.environ.get("MPLCONFIGDIR") or (Path(tempfile.gettempdir()) / "onyx-matplotlib"))
os.environ["MPLCONFIGDIR"] = str(_mpl_dir)
_mpl_dir.mkdir(parents=True, exist_ok=True)
matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402

_KIND_COLORS: dict[str, str] = {
    "directory_authority": "#f59e0b",
    "guard_relay": "#06b6d4",
    "middle_relay": "#3b82f6",
    "exit_relay": "#ef4444",
    "tor_client": "#10b981",
    "bridge": "#a855f7",
    "onion_service": "#ec4899",
    "server": "#6366f1",
    "router": "#64748b",
}


def _file_sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def render_topology_diagram(topology_doc: dict[str, Any] | None, out_path: Path) -> dict[str, Any] | None:
    """Render a clean topology node/link diagram PNG for Section 4 & Section 16."""
    if not topology_doc or not topology_doc.get("nodes"):
        return None
    nodes = topology_doc.get("nodes", [])
    links = topology_doc.get("links", [])

    fig, ax = plt.subplots(figsize=(7.6, 3.8), dpi=160)
    fig.patch.set_facecolor("#0f172a")
    ax.set_facecolor("#0f172a")

    positions: dict[str, tuple[float, float]] = {}
    for idx, node in enumerate(nodes):
        nid = str(node.get("id", f"n{idx}"))
        layout = node.get("layout") or {}
        arch = layout.get("architect")
        if isinstance(arch, (list, tuple)) and len(arch) == 2:
            positions[nid] = (float(arch[0]), -float(arch[1]))
        else:
            angle = 2.0 * math.pi * idx / max(1, len(nodes))
            positions[nid] = (math.cos(angle) * 200.0, math.sin(angle) * 140.0)

    for lnk in links:
        a = str(lnk.get("a", ""))
        b = str(lnk.get("b", ""))
        if a not in positions or b not in positions:
            continue
        xa, ya = positions[a]
        xb, yb = positions[b]
        is_logical = lnk.get("kind") == "logical"
        ax.plot(
            [xa, xb],
            [ya, yb],
            color="#334155" if not is_logical else "#475569",
            linestyle="--" if is_logical else "-",
            linewidth=1.1,
            zorder=1,
        )

    kinds_plotted: set[str] = set()
    for node in nodes:
        nid = str(node.get("id", ""))
        if nid not in positions:
            continue
        x, y = positions[nid]
        kind = str(node.get("kind", "server"))
        color = _KIND_COLORS.get(kind, "#94a3b8")
        label = kind.replace("_", " ") if kind not in kinds_plotted else None
        kinds_plotted.add(kind)
        ax.scatter([x], [y], s=140, color=color, edgecolors="#e2e8f0", linewidths=0.9, zorder=3, label=label)
        ax.text(
            x,
            y - 18,
            str(node.get("name", nid)),
            color="#e2e8f0",
            fontsize=7,
            ha="center",
            va="top",
            zorder=4,
        )

    topo_name = topology_doc.get("name", "Lab Topology")
    ax.set_title(
        f"Topology: {topo_name} ({len(nodes)} nodes, {len(links)} links) [REAL]",
        color="#e2e8f0",
        fontsize=9.5,
        pad=10,
    )
    ax.axis("off")
    if kinds_plotted:
        ax.legend(
            loc="upper right",
            fontsize=6.5,
            frameon=True,
            facecolor="#1e293b",
            edgecolor="#334155",
            labelcolor="#cbd5e1",
            ncol=2,
        )
    fig.tight_layout()
    out_path.parent.mkdir(parents=True, exist_ok=True)
    fig.savefig(out_path, dpi=160, facecolor=fig.get_facecolor())
    plt.close(fig)
    return {
        "id": "fig_topology",
        "title": "Figure 1: Laboratory Topology Diagram",
        "mode": "REAL",
        "path": str(out_path),
        "sha256": _file_sha256(out_path),
    }


def render_phase_performance_chart(
    phase_metric_rows: list[dict[str, Any]],
    out_path: Path,
) -> dict[str, Any] | None:
    """Render a phase-by-phase metric bar chart with 95% CI error bars."""
    usable = [r for r in phase_metric_rows if r.get("mean") is not None and r.get("n", 0) > 0]
    if not usable:
        return None
    # Pick primary metric with highest row coverage
    metric_counts: dict[str, int] = {}
    for r in usable:
        m = str(r["metric"])
        metric_counts[m] = metric_counts.get(m, 0) + 1
    primary_metric = max(
        metric_counts, key=lambda k: (k in ("rtt_ms", "circ_build_ms", "ttfb_ms"), metric_counts[k])
    )
    rows = [r for r in usable if r["metric"] == primary_metric][:12]
    unit = str(rows[0].get("unit", ""))

    labels = [f"{r['run_label']}\n{r['phase']} (n={r['n']})" for r in rows]
    means = [float(r["mean"]) for r in rows]
    yerr_low: list[float] = []
    yerr_high: list[float] = []
    for r in rows:
        mean_v = float(r["mean"])
        ci = r.get("ci_95")
        if isinstance(ci, list) and len(ci) == 2 and ci[0] is not None and ci[1] is not None:
            yerr_low.append(max(0.0, mean_v - float(ci[0])))
            yerr_high.append(max(0.0, float(ci[1]) - mean_v))
        else:
            std_v = float(r.get("std") or 0.0)
            yerr_low.append(std_v)
            yerr_high.append(std_v)

    fig, ax = plt.subplots(figsize=(7.6, 3.6), dpi=160)
    fig.patch.set_facecolor("#0f172a")
    ax.set_facecolor("#0f172a")
    x = list(range(len(labels)))
    colors = ["#f59e0b" if r.get("conditions_emulated") else "#06b6d4" for r in rows]
    ax.bar(x, means, color=colors, edgecolor="#e2e8f0", linewidth=0.7, alpha=0.9)
    ax.errorbar(x, means, yerr=[yerr_low, yerr_high], fmt="none", ecolor="#f8fafc", capsize=4, linewidth=1.2)
    ax.set_xticks(x)
    ax.set_xticklabels(labels, fontsize=7, color="#cbd5e1", rotation=15, ha="right")
    ax.set_ylabel(f"{primary_metric} ({unit})", color="#cbd5e1", fontsize=8.5)
    ax.set_title(
        f"Phase Performance Summary: {primary_metric} (Mean ± 95% CI / SD) [INFERRED from REAL]",
        color="#e2e8f0",
        fontsize=9.5,
    )
    ax.tick_params(axis="y", colors="#94a3b8", labelsize=8)
    ax.grid(axis="y", color="#1e293b", linestyle="--", linewidth=0.6)
    for spine in ("top", "right"):
        ax.spines[spine].set_visible(False)
    for spine in ("left", "bottom"):
        ax.spines[spine].set_color("#334155")

    fig.tight_layout()
    out_path.parent.mkdir(parents=True, exist_ok=True)
    fig.savefig(out_path, dpi=160, facecolor=fig.get_facecolor())
    plt.close(fig)
    return {
        "id": "fig_phase_performance",
        "title": f"Figure 2: Phase Performance ({primary_metric})",
        "mode": "INFERRED",
        "path": str(out_path),
        "sha256": _file_sha256(out_path),
    }


def render_timeseries_chart(
    measurements: list[dict[str, Any]],
    out_path: Path,
) -> dict[str, Any] | None:
    """Render chronological real measurement series across phases."""
    if len(measurements) < 2:
        return None
    by_metric: dict[str, list[dict[str, Any]]] = {}
    for m in measurements:
        by_metric.setdefault(str(m["metric"]), []).append(m)
    chosen = max(
        by_metric,
        key=lambda k: (k in ("rtt_ms", "circ_build_ms", "ttfb_ms"), len(by_metric[k])),
    )
    pts = by_metric[chosen]
    if len(pts) < 2:
        return None
    unit = str(pts[0].get("unit", ""))

    fig, ax = plt.subplots(figsize=(7.6, 3.3), dpi=160)
    fig.patch.set_facecolor("#0f172a")
    ax.set_facecolor("#0f172a")

    xs = list(range(1, len(pts) + 1))
    ys = [float(p["value"]) for p in pts]
    emulated_xs = [i for i, p in zip(xs, pts, strict=True) if p.get("conditions_emulated")]
    emulated_ys = [float(p["value"]) for p in pts if p.get("conditions_emulated")]
    clean_xs = [i for i, p in zip(xs, pts, strict=True) if not p.get("conditions_emulated")]
    clean_ys = [float(p["value"]) for p in pts if not p.get("conditions_emulated")]

    ax.plot(xs, ys, color="#38bdf8", linewidth=1.2, alpha=0.75)
    if clean_xs:
        ax.scatter(clean_xs, clean_ys, s=26, color="#10b981", label="Clean baseline [REAL]", zorder=3)
    if emulated_xs:
        ax.scatter(
            emulated_xs, emulated_ys, s=30, color="#f59e0b", label="Emulated condition [REAL]", zorder=4
        )

    ax.set_xlabel("Chronological Sample Index", color="#cbd5e1", fontsize=8.5)
    ax.set_ylabel(f"{chosen} ({unit})", color="#cbd5e1", fontsize=8.5)
    ax.set_title(
        f"Observed Measurement Timeline: {chosen} (n={len(pts)}) [REAL]", color="#e2e8f0", fontsize=9.5
    )
    ax.tick_params(colors="#94a3b8", labelsize=8)
    ax.grid(color="#1e293b", linestyle="--", linewidth=0.6)
    ax.legend(fontsize=7.5, facecolor="#1e293b", edgecolor="#334155", labelcolor="#e2e8f0")
    for spine in ("top", "right"):
        ax.spines[spine].set_visible(False)
    for spine in ("left", "bottom"):
        ax.spines[spine].set_color("#334155")

    fig.tight_layout()
    out_path.parent.mkdir(parents=True, exist_ok=True)
    fig.savefig(out_path, dpi=160, facecolor=fig.get_facecolor())
    plt.close(fig)
    return {
        "id": "fig_timeseries",
        "title": f"Figure 3: Measurement Time Series ({chosen})",
        "mode": "REAL",
        "path": str(out_path),
        "sha256": _file_sha256(out_path),
    }


def render_comparison_chart(
    comparison_doc: dict[str, Any] | None,
    out_path: Path,
) -> dict[str, Any] | None:
    """Render pairwise run comparison chart when 2+ runs are compared."""
    if not comparison_doc:
        return None
    pairwise = (comparison_doc.get("result") or {}).get("pairwise") or []
    if not pairwise:
        return None
    rows = pairwise[:8]
    labels = [f"{p['metric']}\n({p['run_a'][-6:]} vs {p['run_b'][-6:]})" for p in rows]
    deltas = [float(p.get("delta_mean") or 0.0) for p in rows]

    fig, ax = plt.subplots(figsize=(7.6, 3.2), dpi=160)
    fig.patch.set_facecolor("#0f172a")
    ax.set_facecolor("#0f172a")
    x = list(range(len(labels)))
    colors = ["#22d3ee" if d >= 0 else "#f43f5e" for d in deltas]
    ax.barh(x, deltas, color=colors, edgecolor="#e2e8f0", linewidth=0.6)
    ax.axvline(0.0, color="#94a3b8", linewidth=0.9)
    ax.set_yticks(x)
    ax.set_yticklabels(labels, fontsize=7.5, color="#cbd5e1")
    ax.set_xlabel("Mean Difference (Run B - Run A)", color="#cbd5e1", fontsize=8.5)
    ax.set_title("Multi-Run Statistical Comparison (Delta Mean) [INFERRED]", color="#e2e8f0", fontsize=9.5)
    ax.tick_params(axis="x", colors="#94a3b8", labelsize=8)
    ax.grid(axis="x", color="#1e293b", linestyle="--", linewidth=0.6)
    for spine in ("top", "right"):
        ax.spines[spine].set_visible(False)
    for spine in ("left", "bottom"):
        ax.spines[spine].set_color("#334155")

    fig.tight_layout()
    out_path.parent.mkdir(parents=True, exist_ok=True)
    fig.savefig(out_path, dpi=160, facecolor=fig.get_facecolor())
    plt.close(fig)
    return {
        "id": "fig_comparison",
        "title": "Figure 4: Multi-Run Comparison Delta Chart",
        "mode": "INFERRED",
        "path": str(out_path),
        "sha256": _file_sha256(out_path),
    }
