import type { SectionId } from "../types/api";

export interface NavSectionMeta {
  id: SectionId;
  label: string;
  group:
    | "Core & Topology"
    | "Tor & Protocols"
    | "Security Labs"
    | "Packet & Analytics"
    | "Operations";
  phase: number;
  implemented: boolean;
  requiredCapability?: string;
  summary: string;
}

export const NAV_SECTIONS: NavSectionMeta[] = [
  {
    id: "overview",
    label: "Overview",
    group: "Core & Topology",
    phase: 3,
    implemented: true,
    summary:
      "Real-time control-plane health, host resource telemetry, dynamic admission, and capability status.",
  },
  {
    id: "network-architect",
    label: "Network Architect",
    group: "Core & Topology",
    phase: 4,
    implemented: true,
    requiredCapability: "topology_architect",
    summary:
      "Cisco Packet Tracer-style 2D topology editor with versioned revisions and L3/Tor validation.",
  },
  {
    id: "globe-mode",
    label: "Globe Mode",
    group: "Core & Topology",
    phase: 5,
    implemented: true,
    requiredCapability: "globe_visualization",
    summary:
      "Synchronized 3D Earth visualization (React Three Fiber) sharing topology and runtime events.",
  },
  {
    id: "telemetry-wall",
    label: "Telemetry Wall",
    group: "Core & Topology",
    phase: 18,
    implemented: true,
    summary:
      "Read-only SOC & traffic-insight wall with baseline diffing, top circuits/cables, and side-by-side Globe split.",
  },
  {
    id: "tor-infrastructure",
    label: "Tor Infrastructure",
    group: "Tor & Protocols",
    phase: 6,
    implemented: true,
    requiredCapability: "loopback_tor",
    summary:
      "Private TestingTorNetwork deployment, consensus inspection, daemon health, and torrc auditing.",
  },
  {
    id: "circuit-explorer",
    label: "Circuit Explorer",
    group: "Tor & Protocols",
    phase: 6,
    implemented: true,
    requiredCapability: "loopback_tor",
    summary:
      "Real Tor circuit lifecycle, hop flag mapping, stream attachment, and v3 onion-service intro/rend roles.",
  },
  {
    id: "protocol-laboratory",
    label: "Protocol Laboratory",
    group: "Tor & Protocols",
    phase: 6,
    implemented: true,
    requiredCapability: "loopback_tor",
    summary:
      "Tor transport and bridge configuration inspection, validation, and transport capability comparison.",
  },
  {
    id: "tunnel-observatory",
    label: "Tunnel Observatory",
    group: "Tor & Protocols",
    phase: 6,
    implemented: true,
    requiredCapability: "loopback_tor",
    summary:
      "Transport-layer bridge and pluggable-transport channel observation, ORCONN state, and live SOCKS probes.",
  },
  {
    id: "attack-laboratory",
    label: "Attack Laboratory",
    group: "Security Labs",
    phase: 9,
    implemented: true,
    requiredCapability: "simulation_models",
    summary:
      "Controlled laboratory adversary scenarios: relay vantage designation, correlation, WF, Sybil, availability.",
  },
  {
    id: "defence-laboratory",
    label: "Defence Laboratory",
    group: "Security Labs",
    phase: 10,
    implemented: true,
    requiredCapability: "loopback_tor",
    summary:
      "Node isolation, padding/shaping trade-offs, config drift checks, and phased attack-vs-defence evaluation.",
  },
  {
    id: "adversary-console",
    label: "Adversary Console",
    group: "Security Labs",
    phase: 9,
    implemented: true,
    requiredCapability: "simulation_models",
    summary:
      "Adversary Model Engine profile editor enforcing strict vantage-point data visibility boundaries.",
  },
  {
    id: "packet-intelligence",
    label: "Packet Intelligence",
    group: "Packet & Analytics",
    phase: 8,
    implemented: true,
    requiredCapability: "offline_pcap_analysis",
    summary:
      "dumpcap PCAPNG capture and TShark dissection distinguishing IP packets, TCP segments, and TLS 1.3 records.",
  },
  {
    id: "traffic-research",
    label: "Traffic Research",
    group: "Packet & Analytics",
    phase: 11,
    implemented: true,
    requiredCapability: "simulation_models",
    summary:
      "Statistical correlation, website fingerprinting evaluation with isolated splits, and anomaly detection.",
  },
  {
    id: "performance-laboratory",
    label: "Performance Laboratory",
    group: "Packet & Analytics",
    phase: 7,
    implemented: true,
    requiredCapability: "traffic_emulation",
    summary:
      "Kernel network emulation (routed namespaces, htb/netem/tbf, nftables partitions) and active RTT/goodput probes.",
  },
  {
    id: "experiment-builder",
    label: "Experiment Builder",
    group: "Operations",
    phase: 12,
    implemented: true,
    summary:
      "Repeatable multi-phase experiment definitions, seeded schedules, and S01–S30 scenario catalogue.",
  },
  {
    id: "event-timeline",
    label: "Event Timeline",
    group: "Operations",
    phase: 3,
    implemented: true,
    summary: "Centralized monotonic sequence-ordered event stream across all ONYX subsystems.",
  },
  {
    id: "reports",
    label: "Reports",
    group: "Operations",
    phase: 12,
    implemented: true,
    summary:
      "Reproducible PDF, CSV, and JSON research reports with provenance grouping and artefact SHA-256 hashes.",
  },
  {
    id: "settings",
    label: "Settings",
    group: "Operations",
    phase: 3,
    implemented: true,
    summary:
      "Operator authentication, dynamic resource profile configuration, filesystem checks, and diagnostics.",
  },
];
