import type { GeoStoreState } from "../../stores/geoStore";
import type { TelemetryDeltaMetric } from "./VivaTeleprompterCard";

export interface StageTelemetrySnapshot {
  nodeCount: number;
  meanRttMs: number;
  meanLossPct: number;
  correlationRiskPct: number;
  wfRecall: number;
  paddingOverheadPct: number;
  legitSurvivalPct: number;
  floodThrottledPct: number;
  cleartextLeaks: number;
  confluxGainPct: number;
}

export function captureLiveGeoSnapshot(state: GeoStoreState): StageTelemetrySnapshot {
  const physList = Object.values(state.linkPhysics ?? {});
  const meanRttMs =
    physList.length > 0
      ? physList.reduce((acc, lp) => acc + (lp.rtt_ms ?? 0), 0) / physList.length
      : 0;
  const meanLossPct =
    physList.length > 0
      ? physList.reduce((acc, lp) => acc + (lp.loss_pct ?? 0), 0) / physList.length
      : 0;
  const cmp = state.circuitPadding.classifier_comparison;
  const wfRecall = state.circuitPadding.enabled
    ? (cmp?.after?.recall ?? 0.34)
    : (cmp?.before?.recall ?? 0.91);

  return {
    nodeCount: Object.keys(state.nodes ?? {}).length,
    meanRttMs,
    meanLossPct,
    correlationRiskPct: state.agencyTradecraft.overall_correlation_risk_pct,
    wfRecall,
    paddingOverheadPct: state.circuitPadding.padding_overhead_pct,
    legitSurvivalPct: state.onionPow.legit_survival_pct,
    floodThrottledPct: state.onionPow.flood_throttled_pct,
    cleartextLeaks: state.agencyTradecraft.operations.rogue_exit_tamper.cleartext_leak_alerts,
    confluxGainPct: state.conflux.enabled ? (state.conflux.gain_pct ?? 0) : 0,
  };
}

export function buildStageTelemetryDeltas(
  stageId: number,
  before: StageTelemetrySnapshot | null,
  live: GeoStoreState
): TelemetryDeltaMetric[] {
  const now = captureLiveGeoSnapshot(live);
  const b = before ?? now;
  const subTap = live.agencyTradecraft.operations.subsea_tap;
  const satOp = live.agencyTradecraft.operations.satellite_jam_spoof;
  const wmOp = live.agencyTradecraft.operations.flow_watermark;
  const ogOp = live.agencyTradecraft.operations.onion_guard_discovery;
  const exitOp = live.agencyTradecraft.operations.rogue_exit_tamper;

  switch (stageId) {
    case 1:
      return [
        {
          label: "Multi-Country Nodes",
          before: `${b.nodeCount} nodes`,
          after: `${now.nodeCount} nodes`,
          direction: now.nodeCount >= b.nodeCount ? "up" : "neutral",
          tone: "info",
        },
        {
          label: "Active Continents / Nations",
          before: "Baseline",
          after: `${new Set(Object.values(live.nodes).map((n) => n.country_code)).size} countries`,
          direction: "up",
          tone: "good",
        },
      ];
    case 2:
      return [
        {
          label: "Mean Fiber RTT (tc netem)",
          before: `${b.meanRttMs.toFixed(1)} ms`,
          after: `${now.meanRttMs.toFixed(1)} ms`,
          direction: now.meanRttMs > b.meanRttMs ? "up" : "neutral",
          tone: "info",
        },
        {
          label: "Shaped Links",
          before: "0 links",
          after: `${Object.keys(live.linkPhysics).length} links`,
          direction: "up",
          tone: "good",
        },
      ];
    case 3: {
      const xray = live.circuitXrays[0];
      return [
        {
          label: "Active 3-Layer Circuits",
          before: "Opaque TLS",
          after: `${live.circuitXrays.length} X-Ray(s)`,
          direction: "up",
          tone: "info",
        },
        {
          label: "End-to-End Circuit RTT",
          before: "1 Hop",
          after: xray ? `${xray.total_rtt_ms.toFixed(1)} ms (3 Peels)` : `${now.meanRttMs.toFixed(1)} ms`,
          direction: "neutral",
          tone: "good",
        },
      ];
    }
    case 4:
      return [
        {
          label: "Conflux Multipath Gain",
          before: "Single Leg (0%)",
          after: live.conflux.enabled ? `+${(live.conflux.gain_pct ?? 0).toFixed(1)}%` : "Disabled",
          direction: live.conflux.enabled ? "up" : "neutral",
          tone: live.conflux.enabled ? "good" : "info",
        },
        {
          label: "Combined Goodput",
          before: `${(live.conflux.leg_a_throughput_mbps ?? 0).toFixed(1)} Mbps`,
          after: `${(live.conflux.combined_throughput_mbps ?? 0).toFixed(1)} Mbps`,
          direction: "up",
          tone: "good",
        },
      ];
    case 5: {
      const severed = live.cables.filter((c) => c.status === "severed").length;
      return [
        {
          label: "Subsea Cables Operational",
          before: `${live.cables.length}/${live.cables.length}`,
          after: `${live.cables.length - severed}/${live.cables.length}`,
          direction: severed > 0 ? "down" : "neutral",
          tone: severed > 0 ? "bad" : "good",
        },
        {
          label: "Failover Mean RTT",
          before: `${b.meanRttMs.toFixed(1)} ms`,
          after: `${now.meanRttMs.toFixed(1)} ms`,
          direction: now.meanRttMs >= b.meanRttMs ? "up" : "down",
          tone: "info",
        },
      ];
    }
    case 6:
      return [
        {
          label: "Upstream Corr. Confidence",
          before: "94.2% (Tapped)",
          after: `${subTap.correlation_confidence_pct.toFixed(1)}% (${subTap.mitigated ? "LEO/Disjoint" : "Exposed"})`,
          direction: subTap.mitigated ? "down" : "up",
          tone: subTap.mitigated ? "good" : "bad",
        },
        {
          label: "Active Agency Profile",
          before: "Unmonitored",
          after: `${live.agencyTradecraft.profile_short_label} (${live.agencyTradecraft.watched_node_ids.length} nodes)`,
          direction: "neutral",
          tone: subTap.mitigated ? "good" : "bad",
        },
      ];
    case 7:
      return [
        {
          label: "Orbital Packet Loss",
          before: "74.5% (Jammed)",
          after: `${satOp.packet_loss_pct.toFixed(1)}% (${satOp.mitigated ? "Failover OK" : "Jammed"})`,
          direction: satOp.mitigated ? "down" : "up",
          tone: satOp.mitigated ? "good" : "bad",
        },
        {
          label: "Orbital Latency Penalty",
          before: "+168.0 ms",
          after: `+${satOp.added_rtt_ms.toFixed(1)} ms`,
          direction: satOp.mitigated ? "down" : "up",
          tone: satOp.mitigated ? "good" : "bad",
        },
      ];
    case 8: {
      const activeDpi = Object.values(live.censorship).find((c) => c.mode !== "off");
      return [
        {
          label: "National DPI Status",
          before: "Standard Tor Blocked",
          after: activeDpi
            ? activeDpi.effective_blocked
              ? `BLOCKED (${activeDpi.country_code})`
              : `PIERCED via ${activeDpi.bypass_method.toUpperCase()}`
            : "Unrestricted",
          direction: activeDpi && !activeDpi.effective_blocked ? "up" : "down",
          tone: activeDpi && !activeDpi.effective_blocked ? "good" : "bad",
        },
        {
          label: "Enforced Censorship Rules",
          before: "0 countries",
          after: `${Object.values(live.censorship).filter((c) => c.mode !== "off").length} country active`,
          direction: "neutral",
          tone: "info",
        },
      ];
    }
    case 9:
      return [
        {
          label: "WF Classifier Recall (Undefended)",
          before: "Chance (10%)",
          after: `${(now.wfRecall * 100).toFixed(1)}%`,
          direction: "up",
          tone: "bad",
        },
        {
          label: "Active Traffic Probes",
          before: "0 attacks",
          after: `${live.activeCommands.filter((c) => c.category === "attack").length} active`,
          direction: "up",
          tone: "bad",
        },
      ];
    case 10: {
      const beforeRec = (live.circuitPadding.classifier_comparison?.before?.recall ?? 0.914) * 100;
      const afterRec = (live.circuitPadding.classifier_comparison?.after?.recall ?? 0.31) * 100;
      return [
        {
          label: "WF/HS Classifier Recall",
          before: `${beforeRec.toFixed(1)}%`,
          after: `${afterRec.toFixed(1)}% (${live.circuitPadding.current_state})`,
          direction: "down",
          tone: "good",
        },
        {
          label: "CIRCPAD Cell Overhead",
          before: "0.0%",
          after: `+${live.circuitPadding.padding_overhead_pct.toFixed(1)}%`,
          direction: "up",
          tone: "info",
        },
      ];
    }
    case 11:
      return [
        {
          label: "Watermark SNR (Middle Hop)",
          before: "+14.6 dB",
          after: `${wmOp.watermark_snr_db >= 0 ? "+" : ""}${wmOp.watermark_snr_db.toFixed(1)} dB`,
          direction: wmOp.mitigated ? "down" : "up",
          tone: wmOp.mitigated ? "good" : "bad",
        },
        {
          label: "Watermark Corr. Lock",
          before: "96.4%",
          after: `${wmOp.correlation_confidence_pct.toFixed(1)}%`,
          direction: wmOp.mitigated ? "down" : "up",
          tone: wmOp.mitigated ? "good" : "bad",
        },
      ];
    case 12:
      return [
        {
          label: "Exit Cleartext / DNS Leaks",
          before: "7 alerts",
          after: `${exitOp.cleartext_leak_alerts} alerts (${exitOp.mitigated ? ".onion E2E" : "Rogue Exit"})`,
          direction: exitOp.mitigated ? "down" : "up",
          tone: exitOp.mitigated ? "good" : "bad",
        },
        {
          label: "S24 Quarantine Status",
          before: "Guard Eclipsed",
          after: live.activeCommands.some((c) => c.command_id === "s24_node_isolation")
            ? "ISOLATED & EVACUATED"
            : "Exposed",
          direction: "up",
          tone: "good",
        },
      ];
    case 13:
      return [
        {
          label: "BGP Hijack / ROA Status",
          before: "Hijacked (/25)",
          after: live.rpkiDefense.enabled
            ? `DEFLECTED (${live.rpkiDefense.deflected_announcements.length} ROA)`
            : live.bgpHijack.active
              ? `HIJACKED (${live.bgpHijack.rogue_as})`
              : "Nominal",
          direction: live.rpkiDefense.enabled ? "down" : "up",
          tone: live.rpkiDefense.enabled ? "good" : "bad",
        },
        {
          label: "Circuit Evacuation",
          before: `${live.bgpHijack.detour_added_rtt_ms.toFixed(0)} ms detour`,
          after: live.rpkiDefense.evacuated_circuit ? "Resilient Guard Active" : "Pending",
          direction: "up",
          tone: live.rpkiDefense.enabled ? "good" : "info",
        },
      ];
    case 14:
    default:
      return [
        {
          label: "Equi-X Flood Throttled / Survival",
          before: "Overwhelmed",
          after: `${live.onionPow.flood_throttled_pct.toFixed(0)}% dropped · ${live.onionPow.legit_survival_pct.toFixed(0)}% legit`,
          direction: "up",
          tone: "good",
        },
        {
          label: "Guard Discovery Risk (Vanguards)",
          before: "88.7%",
          after: `${ogOp.guard_discovery_prob_pct.toFixed(1)}% · ${live.lastResearchBundle ? "ZIP Exported" : "Ready"}`,
          direction: "down",
          tone: "good",
        },
      ];
  }
}
